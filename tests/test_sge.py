from datetime import timedelta
from io import StringIO
from typing import Any, Dict, Optional, cast

import pytest

from psij import Job, JobExecutor, JobSpec, JobAttributes, ResourceSpecV1, JobState
from psij.executors.batch.sge import SGEJobExecutor, SGEExecutorConfig


_QSTAT_XML = """<?xml version='1.0'?>
<job_info xmlns:xsd="qstat.xsd">
  <queue_info>
    <job_list state="running">
      <JB_job_number>101</JB_job_number>
      <JAT_prio>0.55500</JAT_prio>
      <JB_name>job1</JB_name>
      <JB_owner>user</JB_owner>
      <state>r</state>
      <queue_name>all.q@node1</queue_name>
      <slots>4</slots>
    </job_list>
    <job_list state="running">
      <JB_job_number>105</JB_job_number>
      <JB_name>job5</JB_name>
      <state>dr</state>
      <slots>1</slots>
    </job_list>
  </queue_info>
  <job_info>
    <job_list state="pending">
      <JB_job_number>102</JB_job_number>
      <JB_name>job2</JB_name>
      <state>qw</state>
      <slots>1</slots>
    </job_list>
    <job_list state="pending">
      <JB_job_number>103</JB_job_number>
      <JB_name>job3</JB_name>
      <state>hqw</state>
      <slots>1</slots>
    </job_list>
    <job_list state="pending">
      <JB_job_number>104</JB_job_number>
      <JB_name>job4</JB_name>
      <state>Eqw</state>
      <slots>1</slots>
    </job_list>
  </job_info>
</job_info>
"""


def _executor(pe: Optional[str] = None, **kwargs: Any) -> SGEJobExecutor:
    config = SGEExecutorConfig(parallel_environment=pe, **kwargs)
    ex = JobExecutor.get_instance('sge', config=config)
    # the plugin system loads its own copy of the executor module, so isinstance() against
    # the class imported here would fail
    assert type(ex).__name__ == 'SGEJobExecutor'
    return cast(SGEJobExecutor, ex)


def _script(ex: SGEJobExecutor, job: Job) -> str:
    f = StringIO()
    ex.generate_submit_script(job, ex._create_script_context(job), f)
    return f.getvalue()


def _job(resources: Optional[ResourceSpecV1] = None,
         custom: Optional[Dict[str, object]] = None,
         duration: Optional[timedelta] = None) -> Job:
    attrs = JobAttributes(custom_attributes=custom)
    if duration:
        attrs.duration = duration
    spec = JobSpec('/bin/date', resources=resources, attributes=attrs)
    spec.launcher = 'single'
    return Job(spec)


def test_parse_status_output() -> None:
    ex = _executor()
    r = ex.parse_status_output(0, _QSTAT_XML)
    assert r['101'].state == JobState.ACTIVE
    assert r['102'].state == JobState.QUEUED
    assert r['103'].state == JobState.QUEUED
    assert r['104'].state == JobState.FAILED
    assert r['104'].message is not None and 'qstat -j 104' in r['104'].message
    assert r['105'].state == JobState.CANCELED


@pytest.mark.parametrize('state,expected', [
    ('r', JobState.ACTIVE), ('t', JobState.ACTIVE), ('Rr', JobState.ACTIVE),
    ('Rq', JobState.QUEUED), ('qw', JobState.QUEUED), ('hqw', JobState.QUEUED),
    ('s', JobState.ACTIVE), ('Sr', JobState.ACTIVE), ('Eqw', JobState.FAILED),
    ('dr', JobState.CANCELED), ('dt', JobState.CANCELED)])
def test_states(state: str, expected: JobState) -> None:
    assert _executor()._get_state(state) == expected


def test_parse_status_failure() -> None:
    with pytest.raises(RuntimeError):
        _executor().parse_status_output(1, 'error')


def test_canceled_job_missing_from_qstat() -> None:
    ex = _executor()
    assert ex.get_cancel_command('200') == ['qdel', '200']
    r = ex.parse_status_output(0, _QSTAT_XML)
    assert r['200'].state == JobState.CANCELED
    # reported only once
    assert '200' not in ex.parse_status_output(0, _QSTAT_XML)


def test_job_id_from_submit_output() -> None:
    ex = _executor()
    assert ex.job_id_from_submit_output('12345\n') == '12345'
    assert ex.job_id_from_submit_output('12345.1-10:1\n') == '12345'


def test_parse_list_output() -> None:
    out = ('job-ID  prior   name       user         state submit/start at     queue  slots\n'
           '-----------------------------------------------------------------------------\n'
           '    101 0.55500 job1       user         r     01/01/2026 10:00:00 all.q@n1  4\n'
           '    102 0.00000 job2       user         qw    01/01/2026 10:00:00           1\n')
    assert _executor().parse_list_output(out) == ['101', '102']


def test_script_pe_from_config() -> None:
    s = _script(_executor('mpi'), _job(ResourceSpecV1(node_count=2, processes_per_node=4)))
    assert '#$ -pe mpi 8' in s


def test_script_pe_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('PSIJ_SGE_PE', 'smp')
    s = _script(_executor(), _job(ResourceSpecV1(process_count=3)))
    assert '#$ -pe smp 3' in s


def test_script_no_pe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv('PSIJ_SGE_PE', raising=False)
    s = _script(_executor(), _job(ResourceSpecV1()))
    assert '-pe' not in s


def test_script_pe_override() -> None:
    s = _script(_executor('mpi'), _job(ResourceSpecV1(process_count=4),
                                       custom={'sge.pe': 'orte'}))
    assert '#$ -pe orte 4' in s
    assert s.count('-pe') == 1
    assert '#$ -pe mpi' not in s


def test_script_resources() -> None:
    res = ResourceSpecV1(process_count=4, memory=4 * 1024 * 1024 * 1024,
                         exclusive_node_use=True)
    s = _script(_executor('mpi'), _job(res, duration=timedelta(hours=1, minutes=30)))
    # 4 GiB total over 4 slots -> 1 GiB per slot
    assert '#$ -l h_vmem=1048576K' in s
    assert '#$ -l exclusive=true' in s
    assert '#$ -l h_rt=1:30:0' in s


def test_script_custom_attributes() -> None:
    s = _script(_executor(), _job(custom={'sge.P': 'myproject'}))
    assert '#$ -P myproject' in s


def test_script_name_and_directory() -> None:
    job = _job()
    assert job.spec is not None
    job.spec.name = 'myjob'
    job.spec.directory = '/tmp/wd'
    s = _script(_executor(), job)
    assert '#$ -N "myjob"' in s
    assert '#$ -wd "/tmp/wd"' in s
    assert '#$ -cwd' not in s


@pytest.mark.parametrize('name,expected', [
    (None, '#$ -N "date"'),  # defaults to the executable, /bin/date
    ('my job', '#$ -N "my_job"'),
    ('a/b:c@d*e?f', '#$ -N "b_c_d_e_f"'),
])
def test_script_job_name_sanitized(name: Optional[str], expected: str) -> None:
    job = _job()
    assert job.spec is not None
    job.spec.name = name
    s = _script(_executor(), job)
    assert expected in s


def test_script_cpu_cores_per_process() -> None:
    # 2 processes x 4 cores -> 8 slots; 8 GiB over 8 slots -> 1 GiB per slot
    res = ResourceSpecV1(process_count=2, cpu_cores_per_process=4,
                         memory=8 * 1024 * 1024 * 1024)
    s = _script(_executor('smp'), _job(res))
    assert '#$ -pe smp 8' in s
    assert '#$ -l h_vmem=1048576K' in s


def test_script_threaded_single_process() -> None:
    s = _script(_executor('smp'), _job(ResourceSpecV1(process_count=1, cpu_cores_per_process=5)))
    assert '#$ -pe smp 5' in s


def test_script_gpus_per_slot() -> None:
    # 2 processes x 2 GPUs = 4 GPUs over 4 slots (2 x 2 cores) -> 1 per slot
    res = ResourceSpecV1(process_count=2, cpu_cores_per_process=2, gpu_cores_per_process=2)
    s = _script(_executor('smp', gpu_resource='ngpus', gpu_per_slot=True), _job(res))
    assert '#$ -l ngpus=1' in s


def test_script_gpus_per_slot_rounds_up() -> None:
    # 1 GPU over 4 slots -> rounded up to 1 per slot
    res = ResourceSpecV1(process_count=1, cpu_cores_per_process=4, gpu_cores_per_process=1)
    s = _script(_executor('smp', gpu_resource='ngpus', gpu_per_slot=True), _job(res))
    assert '#$ -l ngpus=1' in s


def test_script_gpus_per_job() -> None:
    res = ResourceSpecV1(process_count=2, cpu_cores_per_process=4, gpu_cores_per_process=2)
    s = _script(_executor('smp', gpu_resource='gpu'), _job(res))
    assert '#$ -l gpu=4' in s


def test_script_gpus_without_resource_name(caplog: pytest.LogCaptureFixture) -> None:
    res = ResourceSpecV1(process_count=1, gpu_cores_per_process=1)
    s = _script(_executor('smp'), _job(res))
    directives = [line for line in s.splitlines() if line.startswith('#$ -l')]
    assert not any('gpu' in line for line in directives)
    assert 'no SGE GPU resource is configured' in caplog.text


def test_node_count_warning(caplog: pytest.LogCaptureFixture) -> None:
    _script(_executor('mpi'), _job(ResourceSpecV1(node_count=2, processes_per_node=2)))
    assert 'SGE cannot enforce a node count' in caplog.text
