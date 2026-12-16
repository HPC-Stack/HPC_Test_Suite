
import os
import reframe as rfm
import reframe.utility.sanity as sn


class StreamBuild(rfm.CompileOnlyRegressionTest):
    '''Fixture: build STREAM with Spack on the login node, one build per compiler.

    Spack environment (flags per compiler, target=cascadelake) lives in
    ReFrame/src/stream_env/spack.yaml and is copied into each stage dir.
    '''
    descr = 'Build STREAM with Spack'
    # Fixture is instantiated once per partition/environment of the run test (scope='environment').
    # build_locally=True makes the compile job run on the node where ReFrame runs (login node),
    # so the partition only matters for matching, not for where the build executes.
    valid_systems = ['*']
    valid_prog_environs = ['gnu']         # only for ReFrame matching; compiler comes from the spec
    build_system = 'Spack'
    build_locally = True

    # Spack >= 1.0: compilers are packages, so use package names (oneapi -> intel-oneapi-compilers)
    compiler = parameter(['%gcc', '%intel-oneapi-compilers', '%nvhpc@24.5'])
    array_size = variable(int, value=80000000)
    ntimes = variable(int, value=100)
    target = variable(str, value='cascadelake')
    # '' -> use the Spack install tree of the environment (shared, cached builds).
    # e.g. 'opt/spack' -> install inside the stage dir (isolated, rebuilt every run).
    install_tree = variable(str, value='')

    @run_before('compile')
    def setup_build(self):
        self.prebuild_cmds = [
            'source /home/apps/spack/share/spack/setup-env.sh',
            'spack load binutils/dghwuca',
            # fail early with a clear message if the env directory was not staged
            'test -f stream_env/spack.yaml || '
            '{ echo "ERROR: stream_env/spack.yaml missing in stage dir; contents:" >&2; '
            'ls -laR . >&2; exit 1; }',
        ]
        self.build_system.environment = 'stream_env'
        if self.install_tree:
            self.build_system.install_tree = self.install_tree
        self.build_system.specs = [
            f'stream@5.10 +openmp stream_type=long '
            f'stream_array_size={self.array_size} ntimes={self.ntimes} offset=0 '
            f'{self.compiler} target={self.target}'
        ]
        # log what the environment will really build (flags, compiler, target)
        # (no spec argument: concretizes the environment's own specs)
        self.build_system.preinstall_cmds = [
            'spack -D stream_env spec -l || true'
        ]
        # copy the binary into the stage dir so the run test can use it
        self.postbuild_cmds = [
            'cp $(spack -D stream_env location -i stream)/bin/stream_c.exe .'
        ]

    @sanity_function
    def binary_exists(self):
        return sn.assert_true(
            os.path.isfile(os.path.join(self.stagedir, 'stream_c.exe')),
            msg='stream_c.exe not found after build'
        )


@rfm.simple_test
class StreamRun(rfm.RunOnlyRegressionTest):
    '''Run the prebuilt binary on compute nodes.'''
    descr = 'Run STREAM on compute nodes'
    valid_systems = ['*:cpu', '*:hm']
    valid_prog_environs = ['gnu']

    # 'session' scope only supports run-only fixtures, so use 'environment':
    # one build per (partition, environment, compiler); the build itself runs locally.
    stream_bin = fixture(StreamBuild, scope='environment')

    threads = variable(int, value=48)
    node = variable(str, value='')        # optional: pin to one node
    num_tasks = 1
    exclusive_access = True
    time_limit = '10m'

    @run_after('init')
    def set_threads(self):
        self.num_cpus_per_task = self.threads

    @run_after('setup')
    def set_executable(self):
        self.executable = os.path.join(self.stream_bin.stagedir, 'stream_c.exe')
        if self.node:
            self.job.options = [f'--nodelist={self.node}']

    @run_before('run')
    def setup_run(self):
        self.prerun_cmds = ['hostname', 'ldd ' + self.executable]
        self.env_vars = {
            'OMP_NUM_THREADS': str(self.num_cpus_per_task),
            'OMP_PLACES': 'cores',
            'OMP_PROC_BIND': 'close',   # use 'spread' if threads < cores on a 2-socket node
        }

    @sanity_function
    def validate(self):
        return sn.assert_found(r'Solution Validates', self.stdout)

    def _bw(self, kernel):
        return sn.extractsingle(rf'{kernel}:\s+(\S+)', self.stdout, 1, float)

    @performance_function('MB/s')
    def copy_bw(self):  return self._bw('Copy')

    @performance_function('MB/s')
    def scale_bw(self): return self._bw('Scale')

    @performance_function('MB/s')
    def add_bw(self):   return self._bw('Add')

    @performance_function('MB/s')
    def triad_bw(self): return self._bw('Triad')
