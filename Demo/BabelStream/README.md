# BabelStream Benchmark with ReFrame + Spack

Automated BabelStream test for the `paramrudra.snbose` cluster. BabelStream measures memory
bandwidth with the same kernels as STREAM plus a Dot kernel, and supports many programming
models on **CPU and GPU**. ReFrame builds each (compiler, model) combination with **Spack**
and runs it on compute nodes, reporting **Copy, Mul, Add, Triad and Dot** in MB/s.

---

## 1. Folder layout

```
BabelStream/
├── BabelStream.ipynb               (optional) notebook used to write files and run tests
└── ReFrame/
    ├── babelstream.py              the ReFrame test (build + run, CPU and GPU)
    ├── config/systems/paramrudra/settings.py    cluster definition (partitions, environments)
    └── src/
        └── babelstream_env/
            └── spack.yaml          Spack environment: target + per-compiler C++ flags
```

Rules:
- The Spack environment must be the **folder `src/babelstream_env/`** containing a file named
  `spack.yaml`. The folder name must match `environment = 'babelstream_env'` in the test.
- Run every command from the `BabelStream/` folder (the one containing `ReFrame/`).

---

## 2. Requirements

- ReFrame 4.x (tested with 4.9.3) in your Python virtual environment
- Spack **1.x** at `/home/apps/spack` (the test sources its `setup-env.sh`)
- Compilers known to Spack: `gcc`, `intel-oneapi-compilers`, `nvhpc`
- For GPU: CUDA available to Spack (`spack find cuda`, or `spack external find cuda`)

Spack 1.x note: compilers are packages, so use `%intel-oneapi-compilers`, not `%oneapi`.

---

## 3. One-time setup

1. **CPU partition** in `settings.py`: add the core count so `threads=0` works:
   ```python
   'processor': {'num_cpus': 48}      # use your real number
   ```
2. **GPU partition** (only for GPU models): mark it with the `gpu` feature:
   ```python
   {
       'name': 'gpu',
       'scheduler': 'slurm',
       'launcher': 'srun',
       'access': ['--partition=gpu'],     # your GPU partition
       'environs': ['gnu'],
       'features': ['gpu'],               # required
   },
   ```
3. Check the specs resolve before running ReFrame:
   ```bash
   source /home/apps/spack/share/spack/setup-env.sh
   spack info babelstream
   spack spec -l babelstream +omp %gcc target=cascadelake
   ```
4. Target architecture is `cascadelake`. For another CPU, run `spack arch -t` and change
   `target` in `babelstream.py` and in `spack.yaml` (`packages: all: require`).

---

## 4. Programming models

Defined in the `MODELS` table at the top of `babelstream.py`. Names are used in test names
and `-n` patterns. The spec text uses the real variants from `spack info babelstream` (v5.0).

| Model | Spack spec added | Runs on |
|---|---|---|
| `omp` | `+omp` | CPU |
| `tbb` | `+tbb` | CPU |
| `std-data` | `+std std_submodel=data +std_use_tbb` | CPU |
| `std-indices` | `+std std_submodel=indices +std_use_tbb` | CPU |
| `std-ranges` | `+std std_submodel=ranges +std_use_tbb` | CPU |
| `kokkos` | `+kokkos kokkos_backend=omp ^kokkos@:4` | CPU |
| `raja` | `+raja raja_offload=cpu` | CPU |
| `cuda` | `+cuda cuda_arch=<N>` | GPU |

- The default list is the CPU models. Choose models with an environment variable:
  `BABELSTREAM_MODELS=omp,tbb reframe ...` or `BABELSTREAM_MODELS=cuda reframe ...`.
- A model only builds on matching partitions: CPU models on partitions without the `gpu`
  feature, GPU models on partitions with it. Other combinations show as SKIP.
- Add a model by adding one line to `MODELS` (other variants available: `+rocm`, `+ocl`,
  `+sycl2020`, `+acc`, `+thrust`).
- Pairs known not to build are in `UNSUPPORTED` and are skipped.

---

## 5. Running

List all combinations (nothing runs):
```bash
reframe -C ReFrame/config/systems/paramrudra/settings.py --system paramrudra.snbose \
  -c ReFrame/babelstream.py -l
```

**CPU**, GCC, OpenMP model, 48 threads:
```bash
reframe -C ReFrame/config/systems/paramrudra/settings.py --system paramrudra.snbose:cpu \
  -c ReFrame/babelstream.py -n 'BabelStreamRun.*compiler=%gcc.*model=omp' \
  -S BabelStreamRun.threads=48 -r --performance-report
```

More selections:
```bash
-n 'BabelStreamRun.*compiler=%gcc.*model=(omp|tbb)'     # several models
-n 'BabelStreamRun.*model=omp'                          # all compilers, one model
-n 'BabelStreamRun.*compiler=%gcc'                      # all models, one compiler
```
Test names look like `BabelStreamRun %bs_bin.compiler=%gcc %bs_bin.model=omp`. If `model=`
comes before `compiler=` in your `-l` output, swap the order in the pattern.

**GPU**, CUDA model on the `gpu` partition:
```bash
BABELSTREAM_MODELS=cuda reframe -C ReFrame/config/systems/paramrudra/settings.py \
  --system paramrudra.snbose:gpu -c ReFrame/babelstream.py \
  -n 'BabelStreamRun.*compiler=%gcc.*model=cuda' \
  -S BabelStreamBuild.cuda_arch=80 -r --performance-report
```
`cuda_arch`: 70 = V100, 80 = A100, 90 = H100.

From a notebook cell, prefix with `!` and keep the command on one line.

---

## 6. Options (`-S <TestName>.<variable>=<value>`)

| Option | Default | Meaning |
|---|---|---|
| `BabelStreamRun.threads` | `0` | CPU models: thread count (`0` = all cores of the partition) |
| `BabelStreamRun.proc_bind` | `close` | `OMP_PROC_BIND` (CPU) |
| `BabelStreamRun.places` | `cores` | `OMP_PLACES` (CPU) |
| `BabelStreamRun.array_size` | `0` | `0` = 2^27 (CPU) or 2^28 (GPU) elements |
| `BabelStreamRun.numtimes` | `100` | Iterations per kernel |
| `BabelStreamRun.precision` | `double` | `double` or `float` |
| `BabelStreamRun.device` | `0` | GPU index (GPU models) |
| `BabelStreamRun.gpu_options` | `['--gres=gpu:1']` | Scheduler options for the GPU request |
| `BabelStreamRun.node` | empty | Pin to one node |
| `BabelStreamBuild.cuda_arch` | `80` | CUDA architecture |
| `BabelStreamBuild.target` | `cascadelake` | Spack target |
| `BabelStreamBuild.install_tree` | empty | `opt/spack` = install inside the stage dir |

System and partition come from ReFrame:
```bash
--system paramrudra.snbose            # all partitions
--system paramrudra.snbose:cpu        # one partition
export RFM_SYSTEM=paramrudra.snbose:cpu
```

Notes: OpenMP variables apply to `omp`, `kokkos` (OpenMP backend) and `raja`. The `tbb` and
`std-*` models take their thread count from the job's CPU allocation.

---

## 7. How it works

1. **Build (`BabelStreamBuild`)** runs on the login node. ReFrame copies
   `src/babelstream_env/` into the stage directory, adds a spec such as
   `babelstream +omp %gcc target=cascadelake`, and runs `spack install`.
2. **Compiler flags** come from `spack.yaml` through `when: "%gcc"` style rules on
   `cxxflags` (GCC: `-O3 -march=cascadelake -mprefer-vector-width=512 -ffast-math`;
   oneAPI and NVHPC use their own flags).
3. The installed `<model>-stream` binary is copied to the stage directory as `babelstream.exe`.
4. **Run (`BabelStreamRun`)** executes it with `--arraysize`, `--numtimes` (and `--device` for
   GPU), then parses Copy / Mul / Add / Triad / Dot into performance variables.
5. Sanity check: a `Triad` result line must be present and `Validation failed` must not.

---

## 8. Troubleshooting

Look first in the stage directory
(`/scratch/<user>/reframe/stage/<system>/<partition>/<env>/BabelStreamBuild_<hash>/`):
`rfm_build.out`, `rfm_build.err`, `rfm_build.sh`. For a failed compile, `rfm_build.out`
names the full Spack build log; search it with `grep -n error <log>`.

| Error | Cause and fix |
|---|---|
| `no environment in babelstream_env` | `spack.yaml` is not in `src/babelstream_env/`. Fix the layout (section 1). |
| `No such variant ...` | Wrong variant name for your Spack. Check `spack info babelstream` and edit `MODELS`. |
| `... does not satisfy gcc` | Old compiler name. Use `%intel-oneapi-compilers`, not `%oneapi`. |
| `KeyError: 'bind'` when loading | `bind` is reserved in ReFrame. The variable is called `proc_bind`. |
| `scope 'session' only supports run-only fixtures` | The build fixture must use `scope='environment'`. |
| Kokkos build fails in `main.cpp` | Kokkos 5.x is too new for BabelStream 5.0. The spec pins `^kokkos@:4`. |
| RAJA build fails | Pin an older RAJA in that model's spec, e.g. `^raja@2024.02:2024`, after reading the log. |
| `std-*` fails at link time | TBB not found. Try `std_onedpl_backend=tbb +std_use_onedpl` instead of `+std_use_tbb`. |
| Run SKIPPED: cannot determine core count | Add `'processor': {'num_cpus': N}` to the partition or pass `-S BabelStreamRun.threads=N`. |
| CPU model SKIPPED on the GPU partition (or reverse) | Expected. CPU models only run on partitions without the `gpu` feature. |
| `cuda` fails to concretize | CUDA not available to Spack, or too old for `cuda_arch` (arch 80 needs CUDA 11+, arch 90 needs 12+). Run `spack external find cuda`. |
| `babelstream.exe not found` | Binary name or location differs. Check `bin/` in the install prefix (`spack location -i babelstream`). |
| Illegal instruction | Binary built for `cascadelake` ran on another CPU. Match `target` to the node. |

Useful:
```bash
reframe ... -r --keep-stage-files      # keep stage dirs for inspection
spack compiler list
spack info babelstream
```

---

## 9. Known limitations

- Only the CPU paths have been exercised so far. The GPU path is written but needs a GPU
  partition with the `gpu` feature and CUDA available to Spack.
- The `when:` flag rules in `spack.yaml` should be confirmed on your Spack: the concretized
  spec printed at the start of `rfm_build.out` should show `cxxflags=` and `target=cascadelake`.
  If not, put the flags directly in the ReFrame spec string.
- NVHPC (`-tp=skylake`) and oneAPI (`-xCASCADELAKE`) flags are starting points; tune them
  for your compiler versions.
