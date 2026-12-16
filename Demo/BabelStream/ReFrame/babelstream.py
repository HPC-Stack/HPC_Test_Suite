
import os
import reframe as rfm
import reframe.utility.sanity as sn

# ---------------------------------------------------------------------------
# Programming models. Names are ours (used in test names / -n patterns); `spec` is
# the real Spack variant text of the `babelstream` package (checked against
# `spack info babelstream`, version 5.0).
#   kind : 'cpu' -> runs on partitions WITHOUT the 'gpu' feature
#          'gpu' -> runs on partitions WITH    the 'gpu' feature
#   spec : variants added to `babelstream`; {cuda_arch} is filled from the test variable
# More models (see `spack info babelstream`): hip/rocm (+rocm amdgpu_target=gfx90a),
# ocl (+ocl ocl_backend=pocl), sycl2020 (+sycl2020), acc (+acc), thrust (+thrust ...).
# ---------------------------------------------------------------------------
MODELS = {
    'omp':         {'kind': 'cpu', 'spec': '+omp'},
    'tbb':         {'kind': 'cpu', 'spec': '+tbb'},
    # C++17 parallel algorithms; GCC's libstdc++ needs TBB for std::execution::par
    'std-data':    {'kind': 'cpu', 'spec': '+std std_submodel=data +std_use_tbb'},
    'std-indices': {'kind': 'cpu', 'spec': '+std std_submodel=indices +std_use_tbb'},
    'std-ranges':  {'kind': 'cpu', 'spec': '+std std_submodel=ranges +std_use_tbb'},
    # Kokkos 5.x broke BabelStream 5.0's code (needs C++20 / removed APIs): stay on 4.x
    'kokkos':      {'kind': 'cpu', 'spec': '+kokkos kokkos_backend=omp ^kokkos@:4'},
    'raja':        {'kind': 'cpu', 'spec': '+raja raja_offload=cpu'},
    'cuda':        {'kind': 'gpu', 'spec': '+cuda cuda_arch={cuda_arch}'},
}

# Models tested by default (CPU only). Choose others without editing the file:
#   BABELSTREAM_MODELS=omp,cuda   or   BABELSTREAM_MODELS=cuda
DEFAULT_MODELS = 'omp,tbb,std-data,std-indices,std-ranges,kokkos,raja'
SELECTED = [m for m in os.environ.get('BABELSTREAM_MODELS', DEFAULT_MODELS).split(',') if m]
_unknown = [m for m in SELECTED if m not in MODELS]
if _unknown:
    raise ValueError(f'unknown BabelStream model(s) {_unknown}; known: {sorted(MODELS)}')

# (compiler, model) pairs that are skipped instead of failing. Edit as you learn.
UNSUPPORTED = {
    ('%nvhpc', 'std-ranges'),
    ('%nvhpc', 'kokkos'),
    ('%nvhpc', 'raja'),
    ('%intel-oneapi-compilers', 'cuda'),
}


def _is_gpu_partition(part):
    return 'gpu' in part.features


class BabelStreamBuild(rfm.CompileOnlyRegressionTest):
    '''Fixture: build BabelStream with Spack, one build per compiler and model.

    Spack env (per-compiler flags, target) lives in
    ReFrame/src/babelstream_env/spack.yaml and is copied into each stage dir.
    '''
    descr = 'Build BabelStream with Spack'
    valid_systems = ['*']
    valid_prog_environs = ['gnu']
    build_system = 'Spack'
    build_locally = True

    # Spack >= 1.0: compilers are packages (oneapi -> intel-oneapi-compilers)
    compiler = parameter(['%gcc', '%intel-oneapi-compilers', '%nvhpc@24.5'])
    model = parameter(SELECTED)
    target = variable(str, value='cascadelake')
    cuda_arch = variable(str, value='80')       # 70=V100, 80=A100, 90=H100 ...
    # Pin the CUDA toolkit Spack builds with, so it matches the node's NVIDIA driver.
    # '' = let Spack choose (newest). Examples: '12.2', ':12.4' (12.4 or older)
    cuda_version = variable(str, value='')
    # '' -> shared Spack install tree (cached); 'opt/spack' -> inside stage dir
    install_tree = variable(str, value='')

    @run_before('compile')
    def setup_build(self):
        info = MODELS[self.model]

        # CPU models build only for CPU partitions, GPU models only for GPU partitions
        want_gpu = info['kind'] == 'gpu'
        self.skip_if(
            want_gpu != _is_gpu_partition(self.current_partition),
            f'{self.model} is a {info["kind"]} model; '
            f'partition {self.current_partition.fullname} does not match'
        )
        base_compiler = self.compiler.split('@')[0]
        self.skip_if(
            (base_compiler, self.model) in UNSUPPORTED,
            f'{self.model} is marked unsupported with {base_compiler} (see UNSUPPORTED)'
        )

        self.prebuild_cmds = [
            'source /home/apps/spack/share/spack/setup-env.sh',
            'spack load binutils/dghwuca',
            'test -f babelstream_env/spack.yaml || '
            '{ echo "ERROR: babelstream_env/spack.yaml missing in stage dir; contents:" >&2; '
            'ls -laR . >&2; exit 1; }',
        ]
        self.build_system.environment = 'babelstream_env'
        if self.install_tree:
            self.build_system.install_tree = self.install_tree

        model_spec = info['spec'].format(cuda_arch=self.cuda_arch)
        if self.cuda_version and '+cuda' in model_spec:
            model_spec += f' ^cuda@{self.cuda_version}'
        # Spack syntax: everything after "^dep" belongs to that dependency, so the
        # root's compiler/target must come BEFORE any ^dependency constraints.
        root_part, *dep_parts = model_spec.split('^')
        deps = ' '.join('^' + d.strip() for d in dep_parts)
        self.build_system.specs = [
            f'babelstream {root_part.strip()} {self.compiler} target={self.target} {deps}'.strip()
        ]
        self.build_system.preinstall_cmds = ['spack -D babelstream_env spec -l || true']
        # BabelStream installs <model>-stream (e.g. omp-stream); copy it as babelstream.exe
        self.postbuild_cmds = [
            'cp $(spack -D babelstream_env location -i babelstream)/bin/*-stream babelstream.exe'
        ]

    @sanity_function
    def binary_exists(self):
        return sn.assert_true(
            os.path.isfile(os.path.join(self.stagedir, 'babelstream.exe')),
            msg='babelstream.exe not found after build'
        )


@rfm.simple_test
class BabelStreamRun(rfm.RunOnlyRegressionTest):
    '''Run BabelStream: CPU models on CPU partitions, GPU models on GPU partitions.'''
    descr = 'Run BabelStream'
    valid_systems = ['*']                 # build fixture skips partitions that don't match
    valid_prog_environs = ['gnu']

    bs_bin = fixture(BabelStreamBuild, scope='environment')

    # ---- common knobs (-S BabelStreamRun.<name>=<value>) ----
    array_size = variable(int, value=0)           # 0 -> 2^27 (CPU) / 2^28 (GPU)
    numtimes = variable(int, value=100)
    precision = variable(str, value='double')     # double | float
    node = variable(str, value='')                # optional: pin to one node
    # ---- CPU only ----
    threads = variable(int, value=0)              # 0 = auto (partition core count)
    proc_bind = variable(str, value='close')      # OMP_PROC_BIND
    places = variable(str, value='cores')         # OMP_PLACES
    # ---- GPU only ----
    device = variable(int, value=0)               # --device index
    gpu_options = variable(list, value=['--gres=gpu:1'])   # scheduler options for the GPU
    num_tasks = 1
    exclusive_access = True
    time_limit = '10m'

    @property
    def _is_gpu(self):
        return MODELS[self.bs_bin.model]['kind'] == 'gpu'

    @run_after('setup')
    def configure_job(self):
        if self._is_gpu:
            self.job.options += self.gpu_options
        else:
            n = self.threads
            if n <= 0:
                proc = self.current_partition.processor
                n = proc.num_cpus if proc and proc.num_cpus else 0
            self.skip_if(
                n <= 0,
                'cannot determine core count for this partition; '
                'pass it with -S BabelStreamRun.threads=<N>'
            )
            self.num_cpus_per_task = n
            self.job.num_cpus_per_task = n
        if self.node:
            self.job.options += [f'--nodelist={self.node}']

    @run_after('setup')
    def set_executable(self):
        self.executable = os.path.join(self.bs_bin.stagedir, 'babelstream.exe')
        size = self.array_size or (2**28 if self._is_gpu else 2**27)
        opts = ['--arraysize', str(size), '--numtimes', str(self.numtimes)]
        if self.precision == 'float':
            opts.append('--float')
        if self._is_gpu:
            opts += ['--device', str(self.device)]
        self.executable_opts = opts

    @run_before('run')
    def setup_run(self):
        self.prerun_cmds = ['hostname', 'ldd ' + self.executable]
        if self._is_gpu:
            self.prerun_cmds.append('nvidia-smi -L || true')
        else:
            self.env_vars = {
                'OMP_NUM_THREADS': str(self.num_cpus_per_task),
                'OMP_PLACES': self.places,
                'OMP_PROC_BIND': self.proc_bind,
            }

    @sanity_function
    def validate(self):
        # BabelStream prints "Validation failed ..." (and exits non-zero) on errors
        return sn.all([
            sn.assert_found(r'Triad\s+\d', self.stdout),
            sn.assert_not_found(r'Validation failed', self.stdout),
        ])

    def _bw(self, kernel):
        # columns: Function  MBytes/sec  Min  Max  Average
        return sn.extractsingle(rf'{kernel}\s+(\d\S*)', self.stdout, 1, float)

    @performance_function('MB/s')
    def copy_bw(self):  return self._bw('Copy')

    @performance_function('MB/s')
    def mul_bw(self):   return self._bw('Mul')

    @performance_function('MB/s')
    def add_bw(self):   return self._bw('Add')

    @performance_function('MB/s')
    def triad_bw(self): return self._bw('Triad')

    @performance_function('MB/s')
    def dot_bw(self):   return self._bw('Dot')
