from packaging.version import Version
from psij.descriptor import Descriptor


__PSI_J_EXECUTORS__ = [Descriptor(name='sge', nice_name='Son of Grid Engine',
                                  aliases=['gridengine'], version=Version('0.0.1'),
                                  cls='psij.executors.batch.sge.SGEJobExecutor')]
