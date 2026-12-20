import json

from psij import JobState
from psij.executors.batch.lsf import LsfJobExecutor
from psij.executors.batch.slurm import SlurmJobExecutor


def test_lsf_exit_reason_becomes_message() -> None:
    record = {'JOBID': '1', 'STAT': 'EXIT', 'EXIT_REASON': 'TERM_MEMLIMIT',
              'KILL_REASON': '', 'SUSPEND_REASON': ''}
    executor = LsfJobExecutor.__new__(LsfJobExecutor)
    status = executor.parse_status_output(0, json.dumps({'RECORDS': [record]}))['1']
    assert status.state == JobState.FAILED
    assert status.message == 'TERM_MEMLIMIT'


def test_slurm_reason_with_spaces() -> None:
    executor = SlurmJobExecutor.__new__(SlurmJobExecutor)
    out = 'JOBID ST REASON\n1 PD launch failed requeued held   \n'
    assert executor.parse_status_output(0, out)['1'].state == JobState.QUEUED
