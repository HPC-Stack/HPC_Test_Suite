# STREAM Benchmark with ReFrame + Spack

Automated STREAM (CPU memory bandwidth) test for the `paramrudra.snbose` cluster.
ReFrame builds STREAM with **Spack** (one build per compiler, with optimization flags
for Intel Cascade Lake) and runs it on compute nodes. It reports bandwidth in MB/s for
**Copy, Scale, Add and Triad**.

---

## 1. Folder layout

```
Stream/
├── Stream.ipynb                    (optional) notebook used to write files and run tests
└── ReFrame/
    ├── stream.py                   the ReFrame test (build + run)
    ├── config/systems/paramrudra/settings.py    cluster definition (partitions, environments)
    └── src/
        └── stream_env/
            └── spack.yaml          Spack environment: target + per-compiler flags
```

Rules:
- The Spack environment must be the **folder `src/stream_env/`** containing a file named
  `spack.yaml`. The folder name must match `environment = 'stream_env'` in `stream.py`.
- Run every command from the `Stream/` folder (the one containing `ReFrame/`).

---

## 2. Requirements

- ReFrame 4.x (tested with 4.9.3) in your Python virtual environment
- Spack **1.x** at `/home/apps/spack` (the test sources its `setup-env.sh`)
- Compilers known to Spack: `gcc`, `intel-oneapi-compilers`, `nvhpc`
  (check: `spack compiler list`, `spack find -p gcc intel-oneapi-compilers nvhpc`)
- A ReFrame settings file with a `cpu` partition (and `hm` if used)

Spack 1.x note: compilers are packages, so use `%intel-oneapi-compilers`, not `%oneapi`.

---

## 3. One-time setup

1. In `settings.py`, give the CPU partition its core count so `threads=0` works:
   ```python
   'processor': {'num_cpus': 48}      # use your real number
   ```
2. Check the spec resolves before running ReFrame:
   ```bash
   source /home/apps/spack/share/spack/setup-env.sh
   spack info stream
   spack spec -l stream +openmp %gcc target=cascadelake
   ```
3. Target architecture is `cascadelake`. For another CPU, run `spack arch -t` and change
   `target` in `stream.py` and in `spack.yaml` (`packages: all: require`).

---

## 4. Running

List the tests (nothing runs):
```bash
reframe -C ReFrame/config/systems/paramrudra/settings.py --system paramrudra.snbose \
  -c ReFrame/stream.py -l
```

Run GCC on the `cpu` partition with 48 threads:
```bash
reframe -C ReFrame/config/systems/paramrudra/settings.py --system paramrudra.snbose:cpu \
  -c ReFrame/stream.py -n 'StreamRun.*compiler=%gcc' \
  -S StreamRun.threads=48 -r --performance-report
```

Other compilers:
```bash
-n 'StreamRun.*compiler=%intel-oneapi-compilers'
-n 'StreamRun.*compiler=%nvhpc'
```
Test names look like `StreamRun %stream_bin.compiler=%gcc`. Use `-l` to see them.

From a notebook cell, prefix with `!` and keep the command on one line.

---

## 5. Options (`-S <TestName>.<variable>=<value>`)

| Option | Default | Meaning |
|---|---|---|
| `StreamRun.threads` | `0` | Thread count; `0` = all cores of the partition |
| `StreamRun.proc_bind` | `close` | `OMP_PROC_BIND` (`close`, `spread`, ...) |
| `StreamRun.places` | `cores` | `OMP_PLACES` |
| `StreamRun.node` | empty | Pin to one node |
| `StreamBuild.array_size` | `80000000` | Array elements; keep >= 4x the total L3 cache |
| `StreamBuild.ntimes` | `100` | Repetitions per kernel (best is reported) |
| `StreamBuild.target` | `cascadelake` | Spack target |
| `StreamBuild.install_tree` | empty | `opt/spack` = install inside the stage dir |

System and partition come from ReFrame:
```bash
--system paramrudra.snbose            # all partitions
--system paramrudra.snbose:cpu        # one partition
export RFM_SYSTEM=paramrudra.snbose:cpu
```

Tip: on a two-socket node, using fewer threads than cores often works better with
`-S StreamRun.proc_bind=spread`.

---

## 6. How it works

1. **Build (`StreamBuild`)** runs on the login node. ReFrame copies `src/stream_env/` into
   the stage directory, adds the spec
   `stream@5.10 +openmp stream_type=long stream_array_size=... ntimes=... %<compiler> target=cascadelake`
   and runs `spack install`.
2. **Compiler flags** come from `spack.yaml` through `when: "%gcc"` style rules, e.g. GCC gets
   `-O3 -march=cascadelake -mprefer-vector-width=512 -ffast-math -mcmodel=medium`;
   oneAPI and NVHPC get their own flags. `-mcmodel=medium` is required because each
   array is larger than 2 GB.
3. The binary is copied to the stage directory as `stream_c.exe`.
4. **Run (`StreamRun`)** executes it on a compute node with `OMP_NUM_THREADS`, `OMP_PLACES`,
   `OMP_PROC_BIND` set, and parses Copy / Scale / Add / Triad into performance variables.
5. Sanity check: the output must contain `Solution Validates`.

---

## 7. Troubleshooting

Look first in the stage directory
(`/scratch/<user>/reframe/stage/<system>/<partition>/<env>/StreamBuild_<hash>/`):
`rfm_build.out`, `rfm_build.err`, `rfm_build.sh`.

| Error | Cause and fix |
|---|---|
| `no environment in stream_env` | `spack.yaml` is not in `src/stream_env/`. Fix the layout (section 1). |
| `stream does not satisfy gcc` | Old compiler name. Use `%intel-oneapi-compilers`, not `%oneapi`. |
| `No such variant ...` | Variant name not valid for your Spack. Check `spack info stream`. |
| `KeyError: 'bind'` | `bind` is reserved in ReFrame. The variable is called `proc_bind`. |
| `scope 'session' only supports run-only fixtures` | The build fixture must use `scope='environment'`. |
| Run SKIPPED: cannot determine core count | Add `'processor': {'num_cpus': N}` to the partition or pass `-S StreamRun.threads=N`. |
| Relocation errors at link time | `-mcmodel=medium` missing from the flags for that compiler. |
| Missing library at run time (`libgomp`, `libiomp5`) | The compute node cannot find the compiler runtime. Check the `ldd` output in the job output and load the compiler module in the run step. |
| Illegal instruction | Binary built for `cascadelake` ran on another CPU. Match `target` to the node. |

Useful:
```bash
reframe ... -r --keep-stage-files      # keep stage dirs for inspection
spack compiler list
```

---

## 8. Known limitations

- The `when:` flag rules in `spack.yaml` should be confirmed on your Spack. At the start of
  `rfm_build.out`, check the concretized spec shows `cflags=` and `target=cascadelake`.
  If not, put the flags directly in the ReFrame spec string.
- NVHPC (`-tp=skylake`) and oneAPI (`-xCASCADELAKE`) flags are starting points. Tune them
  for your compiler versions.
