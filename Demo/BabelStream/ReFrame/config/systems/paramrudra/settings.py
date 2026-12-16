
site_configuration = {
    'systems': [
        {
            'name': 'paramrudra.snbose',
            'descr': 'Param Rudra cluster — SNBOSE',
            'hostnames': ['.*'],
            'modules_system': 'spack',
            'stagedir': '/scratch/$USER/reframe/stage',
            'outputdir': '/scratch/$USER/reframe/output',
            'partitions': [
                {
                    'name': 'login',
                    'extras': {'lfs_available': False},
                    'descr': 'Login node — local execution',
                    'scheduler': 'local',
                    'launcher': 'local',
                    'environs': ['gnu', 'intel', 'foss',],
                },
                {
                    'name': 'cpu',
                    'descr': 'CPU compute nodes',
                    'extras': {'lfs_available': False},
                    'scheduler': 'slurm',
                    'launcher': 'local',
                    'access': ['--partition=cpu'],
                    'environs': ['gnu', 'foss', 'intel'],
                    'max_jobs': 100,
                    'resources': [
                        {
                            'name': 'memory',
                            'options': ['--mem={size}', '--time=10:00:00'],
                        }
                    ],
                },
                {
                    'name': 'hm',
                    'descr': 'High-memory nodes',
                    'extras': {'lfs_available': False},
                    'scheduler': 'slurm',
                    'launcher': 'local',
                    'access': ['--partition=hm'],
                    'environs': ['gnu', 'intel'],
                    'max_jobs': 100,
                    'resources': [
                        {
                            'name': 'memory',
                            'options': ['--mem={size}', '--time=10:00:00'],
                        }
                    ],
                },
                {
                    'name': 'gpu',
                    'descr': 'GPU nodes — NVIDIA',
                    'extras': {'lfs_available': True},
                    'modules': ['cuda@12.5.1/klbpcme'],
                    'scheduler': 'slurm',
                    'launcher': 'local',
                    'access': [
                        '--partition=gpu',
                        '--gres=gpu:2',
                        '--time=10:00:00',
                    ],
                    'environs': ['gnu', 'foss', 'nvhpc'],
                    'max_jobs': 100,
                    'features': ['gpu', 'cuda'],       # ← added for skip_unless_any_features
                    'resources': [
                        {
                            'name': 'memory',
                            'options': ['--mem={size}'],
                        }
                    ],
                },
            ],
        }
    ],
    'environments': [
        {
            'name': 'foss',
            'cc':  'mpicc',
            'cxx': 'mpicxx',
            'ftn': 'mpif90',
        },
        {
            'name': 'gnu',
            'cc':  'gcc',
            'cxx': 'g++',
            'ftn': 'gfortran',
        },
        {
            'name': 'intel',
            'cc':  'icc',
            'cxx': 'icpc',
            'ftn': 'ifort',
        },
        {
            'name': 'nvhpc',
            'cc': 'nvc',
            'cxx': 'nvcc',
            'ftn': 'nvfortran',           
        }
    ],
    'logging': [
        {
            'handlers': [
                {
                    'type': 'stream',
                    'name': 'stdout',
                    'level': 'info',
                    'format': '%(message)s',
                },
                {
                    'type': 'file',
                    'name': '/scratch/$USER/reframe/logs/reframe.log',
                    'level': 'debug2',
                    'format': (
                        '[%(asctime)s] %(levelname)s: '
                        '%(check_info)s: %(message)s'
                    ),
                    'append': True,
                },
            ],
            'handlers_perflog': [
                {
                    'type': 'filelog',
                    'basedir': '/scratch/$USER/reframe/perflogs',
                    'prefix': '%(check_system)s/%(check_partition)s',
                    'level': 'info',
                    'format': (
                        '%(check_job_completion_time)s,'
                        'reframe %(version)s,'
                        '%(check_info)s,'
                        'jobid=%(check_jobid)s,'
                        '%(check_perf_var)s=%(check_perf_value)s,'
                        'num_tasks=%(check_num_tasks)s,'
                        'num_tasks_per_node=%(check_num_tasks_per_node)s,'
                        'ref=%(check_perf_ref)s '
                        '(l=%(check_perf_lower_thres)s,'
                        'u=%(check_perf_upper_thres)s),'
                        '%(check_perf_unit)s'
                    ),
                    'append': True,
                },
            ],
        }
    ],
    'storage': [
        {
            'enable': True,
            'backend': 'sqlite',
            'sqlite_db_file': '/scratch/cdacapp01/reframe/reports_db/results.db',
        }
    ],
    'general': [
        {
            'purge_environment': True,
            'report_file': '/scratch/$USER/reframe/reports/run-report-{sessionid}.json',
        }
    ],
}
