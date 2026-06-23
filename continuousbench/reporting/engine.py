import json
import os
import csv
import glob
from datetime import datetime

from continuousbench.collectors.result_collector import ResultCollector


class ReportingEngine:
    def __init__(self):
        self.collector = ResultCollector()

    def generate(self, report_file, output, fmt="html"):
        if fmt == "html":
            return self._generate_html(report_file, output)
        elif fmt == "csv":
            return self._generate_csv(report_file, output)
        elif fmt == "json":
            return self._generate_json_summary(report_file, output)
        else:
            raise ValueError(f"Unsupported format: {fmt}")

    @staticmethod
    def _load_partition_config(system_name, partition_name):
        config_dir = os.path.join(os.path.dirname(__file__), '..', '..', 'config')
        for f in sorted(glob.glob(os.path.join(config_dir, 'systems', '*', '*.py'))):
            if not os.path.isfile(f):
                continue
            try:
                ns = {}
                with open(f) as fh:
                    exec(compile(fh.read(), f, 'exec'), ns)
                for sys_cfg in ns.get("site_configuration", {}).get("systems", []):
                    if sys_cfg.get("name") != system_name:
                        continue
                    for part in sys_cfg.get("partitions", []):
                        if part.get("name") != partition_name:
                            continue
                        out = {}
                        proc = part.get("processor", {})
                        if proc.get("num_cpus"):
                            out["cpu_cores"] = str(proc["num_cpus"])
                        gpu_list = [d for d in part.get("devices", []) if d.get("type") == "gpu"]
                        if gpu_list:
                            names = sorted(set(d.get("model", "GPU") for d in gpu_list))
                            total = sum(d.get("num_devices", 1) for d in gpu_list)
                            out["gpu"] = f"{total}x " + ", ".join(names)
                        return out
            except Exception:
                continue
        return {}

    def _build_system_info(self, testcases, default_hostname="—"):
        info = {"hostname": default_hostname, "cpu_model": "—", "cpu_cores": "—",
                "memory": "—", "gpu": "—", "mpi": "—",
                "scheduler": "—", "system": "—", "partition": "—",
                "num_nodes": "—", "num_tasks": "—", "job_id": "—"}
        for tc in testcases:
            env = self.collector.find_env_sidecar(
                tc.get("outputdir"), tc.get("stagedir")
            )
            if env:
                if env.get("hostname"):
                    info["hostname"] = env["hostname"]
                if "cpu" in env:
                    info["cpu_model"] = env["cpu"].get("model", "—")
                    info["cpu_cores"] = str(env["cpu"].get("cores", "—"))
                if "memory" in env:
                    mem = env["memory"].get("total", "—")
                    if mem != "—":
                        try:
                            mb = int(mem.split()[0]) // 1024
                            info["memory"] = f"{mb} MB"
                        except (ValueError, IndexError):
                            info["memory"] = mem
                if env.get("gpu"):
                    names = sorted(set(g.get("name", "?") for g in env["gpu"] if isinstance(g, dict)))
                    info["gpu"] = ", ".join(names) if names else "—"
                if env.get("mpi"):
                    info["mpi"] = env["mpi"]
                slurm = env.get("slurm", {})
                if slurm.get("SLURM_JOB_ID"):
                    info["job_id"] = slurm["SLURM_JOB_ID"]
                if slurm.get("SLURM_JOB_NUM_NODES"):
                    info["num_nodes"] = slurm["SLURM_JOB_NUM_NODES"]
                if slurm.get("SLURM_NTASKS"):
                    info["num_tasks"] = slurm["SLURM_NTASKS"]
                break
            if tc.get("system"):
                info["system"] = tc["system"]
            if tc.get("partition"):
                info["partition"] = tc["partition"]
            if tc.get("scheduler"):
                info["scheduler"] = tc["scheduler"]
            if tc.get("jobid"):
                info["job_id"] = str(tc["jobid"])
            if tc.get("num_tasks"):
                info["num_tasks"] = str(tc["num_tasks"])
            if info["num_nodes"] == "—" and tc.get("job_nodelist"):
                info["num_nodes"] = str(len(tc["job_nodelist"]))
        if info["system"] and info["partition"]:
            cfg = self._load_partition_config(info["system"], info["partition"])
            if info["cpu_cores"] == "—" and cfg.get("cpu_cores"):
                info["cpu_cores"] = cfg["cpu_cores"]
            if info["gpu"] == "—" and cfg.get("gpu"):
                info["gpu"] = cfg["gpu"]
        return info

    def _generate_html(self, report_file, output):
        report_data = self.collector.load_report(report_file)
        if not report_data:
            return None

        session_hostname = report_data.get("session_info", {}).get("hostname", "unknown")
        testcases = self.collector.extract_testcases(report_data)
        stats = self.collector.summary_stats(testcases)
        sysinfo = self._build_system_info(testcases, default_hostname=session_hostname)

        rows_html = ""
        chart_data = []
        for tc in testcases:
            result = tc["result"] or "?"
            badge_colors = {"pass": "#27ae60", "fail": "#e74c3c", "skip": "#f39c12", "abort": "#95a5a6"}
            color = badge_colors.get(result, "#95a5a6")
            badge = f'<span style="background:{color};color:white;padding:2px 8px;border-radius:3px;font-weight:bold">{result.upper()}</span>'
            tags = ", ".join(tc.get("tags", [])) or "—"
            perf = tc.get("perfvalues", {})
            perf_str = "; ".join(
                f"{k}={v.get('value','?')} {v.get('unit','')}" for k, v in perf.items()
            ) if perf else "—"

            for k, v in perf.items():
                val = v.get("value")
                if val is not None:
                    chart_data.append({"name": tc["name"], "perf": val, "unit": v.get("unit", "")})

            env = self.collector.find_env_sidecar(tc.get("outputdir", ""), tc.get("stagedir"))
            env_rows = ""
            if env:
                env_rows += self._env_to_html_rows(env)

            nodelist = tc.get("job_nodelist", [])
            num_tasks = tc.get("num_tasks")
            num_gpus = tc.get("num_gpus_per_node")

            detail_rows = ""
            detail_rows += f"<tr><td>Time (run)</td><td>{self._fmt_time(tc.get('time_run'))}</td></tr>"
            detail_rows += f"<tr><td>Time (total)</td><td>{self._fmt_time(tc.get('time_total'))}</td></tr>"
            detail_rows += f"<tr><td>Performance</td><td>{perf_str}</td></tr>"
            detail_rows += f"<tr><td>Num Tasks</td><td>{num_tasks if num_tasks is not None else '—'}</td></tr>"
            if num_gpus is not None:
                detail_rows += f"<tr><td>GPUs per Node</td><td>{num_gpus}</td></tr>"
            if nodelist:
                detail_rows += f"<tr><td>Node List</td><td>{', '.join(nodelist)}</td></tr>"
            detail_rows += env_rows

            rows_html += f"""
            <div class="test-card">
                <div class="test-header" onclick="this.nextElementSibling.classList.toggle('open')">
                    <div>
                        <div class="test-name">{tc['name']} {badge}</div>
                        <div class="test-meta">{tc['system']}:{tc['partition']} | {tc['environ']} | tags: {tags}</div>
                    </div>
                    <span class="collapse-toggle">&#9656;</span>
                </div>
                <div class="details">
                    <table>
                        {detail_rows}
                    </table>
                </div>
            </div>"""

        perf_json = json.dumps(chart_data)
        stats_json = json.dumps({
            "passed": stats["passed"], "failed": stats["failed"],
            "skipped": stats["skipped"], "aborted": stats["aborted"]
        })

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Continus Bench Report — {sysinfo['hostname']}</title>
<script defer src="https://cdn.jsdelivr.net/npm/chart.js@4.4.7/dist/chart.umd.min.js"></script>
<style>
* {{ margin:0; padding:0; box-sizing:border-box; }}
body {{ font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; background:#f5f6fa; color:#2c3e50; padding:20px; }}
.header {{ background:linear-gradient(135deg,#2c3e50,#34495e); color:white; padding:24px 32px; border-radius:8px; margin-bottom:20px; }}
.header h1 {{ font-size:1.6em; }}
.header .meta {{ color:#bdc3c7; font-size:0.9em; }}
.system-panel {{ background:white; border-radius:8px; box-shadow:0 1px 3px rgba(0,0,0,0.1); padding:20px 24px; margin-bottom:20px; }}
.system-panel h2 {{ font-size:1.1em; color:#2c3e50; margin-bottom:12px; }}
.system-grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:12px; }}
.system-item {{ font-size:0.9em; }}
.system-item .label {{ color:#7f8c8d; font-size:0.85em; }}
.system-item .value {{ font-weight:600; }}
.summary {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(120px,1fr)); gap:12px; margin-bottom:20px; }}
.stat-card {{ background:white; padding:16px; border-radius:8px; box-shadow:0 1px 3px rgba(0,0,0,0.1); text-align:center; }}
.stat-card .num {{ font-size:2em; font-weight:bold; }}
.pass .num {{ color:#27ae60; }}
.fail .num {{ color:#e74c3c; }}
.skip .num {{ color:#f39c12; }}
.charts {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-bottom:20px; }}
.chart-card {{ background:white; border-radius:8px; box-shadow:0 1px 3px rgba(0,0,0,0.1); padding:16px; }}
.chart-card h3 {{ font-size:1em; color:#2c3e50; margin-bottom:8px; text-align:center; }}
@media (max-width:800px) {{ .charts {{ grid-template-columns:1fr; }} }}
.test-card {{ background:white; border-radius:8px; box-shadow:0 1px 3px rgba(0,0,0,0.1); margin-bottom:12px; overflow:hidden; }}
.test-header {{ padding:14px 20px; cursor:pointer; display:flex; justify-content:space-between; align-items:center; }}
.test-header:hover {{ background:#f8f9fa; }}
.test-name {{ font-weight:600; word-break:break-all; }}
.test-meta {{ font-size:0.85em; color:#7f8c8d; }}
.details {{ padding:0 20px 14px; display:none; font-size:0.9em; }}
.details.open {{ display:block; }}
.details table {{ width:100%; border-collapse:collapse; margin-top:8px; }}
.details td {{ padding:6px 10px; border-bottom:1px solid #ecf0f1; vertical-align:top; }}
.details td:first-child {{ font-weight:600; color:#7f8c8d; width:160px; white-space:nowrap; }}
.footer {{ text-align:center; padding:20px; color:#95a5a6; font-size:0.8em; }}
</style>
</head>
<body>
<div class="header">
    <h1>Continus Bench Report</h1>
    <div class="meta">{sysinfo["system"]}:{sysinfo["partition"]} &mdash; {sysinfo["hostname"]} &mdash; {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
</div>

<div class="system-panel">
    <h2>System Information</h2>
    <div class="system-grid">
        <div class="system-item"><div class="label">Hostname</div><div class="value">{sysinfo["hostname"]}</div></div>
        <div class="system-item"><div class="label">System / Partition</div><div class="value">{sysinfo["system"]}:{sysinfo["partition"]}</div></div>
        <div class="system-item"><div class="label">CPU Model</div><div class="value">{sysinfo["cpu_model"]}</div></div>
        <div class="system-item"><div class="label">CPU Cores</div><div class="value">{sysinfo["cpu_cores"]}</div></div>
        <div class="system-item"><div class="label">Memory</div><div class="value">{sysinfo["memory"]}</div></div>
        <div class="system-item"><div class="label">GPU</div><div class="value">{sysinfo["gpu"]}</div></div>
        <div class="system-item"><div class="label">MPI</div><div class="value">{sysinfo["mpi"]}</div></div>
        <div class="system-item"><div class="label">Scheduler</div><div class="value">{sysinfo["scheduler"]}</div></div>
        <div class="system-item"><div class="label">Job ID</div><div class="value">{sysinfo["job_id"]}</div></div>
        <div class="system-item"><div class="label">Nodes / Tasks</div><div class="value">{sysinfo["num_nodes"]} / {sysinfo["num_tasks"]}</div></div>
        <div class="system-item"><div class="label">Report File</div><div class="value">{os.path.basename(report_file)}</div></div>
    </div>
</div>

<div class="summary">
    <div class="stat-card"><div class="num">{stats['total']}</div><div class="label">Total</div></div>
    <div class="stat-card pass"><div class="num">{stats['passed']}</div><div class="label">Passed ({stats['pass_rate']}%)</div></div>
    <div class="stat-card fail"><div class="num">{stats['failed']}</div><div class="label">Failed</div></div>
    <div class="stat-card skip"><div class="num">{stats['skipped']}</div><div class="label">Skipped</div></div>
</div>

<div class="charts">
    <div class="chart-card">
        <h3>Pass / Fail Distribution</h3>
        <canvas id="pieChart" height="200"></canvas>
    </div>
    <div class="chart-card">
        <h3>Performance (ns/day)</h3>
        <canvas id="barChart" height="200"></canvas>
    </div>
</div>

{rows_html}

<div class="footer">Generated by Continus Bench &mdash; {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>

<script>
document.querySelectorAll('.test-header').forEach(h => {{
    h.addEventListener('click', function() {{
        this.nextElementSibling.classList.toggle('open');
        const t = this.querySelector('.collapse-toggle');
        t.textContent = t.textContent === '\\u25b6' ? '\\u25bc' : '\\u25b6';
    }});
}});

try {{
    var stats = {stats_json};
    new Chart(document.getElementById('pieChart'), {{
        type: 'doughnut',
        data: {{
            labels: ['Passed', 'Failed', 'Skipped', 'Aborted'],
            datasets: [{{
                data: [stats.passed, stats.failed, stats.skipped, stats.aborted],
                backgroundColor: ['#27ae60', '#e74c3c', '#f39c12', '#95a5a6']
            }}]
        }},
        options: {{
            responsive: true,
            plugins: {{
                legend: {{ position: 'right', labels: {{ boxWidth: 12, padding: 10 }} }}
            }}
        }}
    }});
}} catch(e) {{}}

try {{
    var perfData = {perf_json};
    var labels = perfData.map(function(d) {{
        var name = d.name;
        name = name.replace(/.*benchmark_info=/g, '');
        name = name.replace(/%nb_impl=/g, ' ');
        name = name.replace(/%num_nodes=/g, 'nodes:');
        name = name.replace(/%/g, ' ');
        name = name.replace(/~.*$/g, '');
        name = name.replace(/GromacsBenchmark /g, '');
        name = name.replace(/GromacsStrongScalingBenchmark /g, '');
        return name.trim().substring(0, 40);
    }});
    var values = perfData.map(function(d) {{ return d.perf; }});
    new Chart(document.getElementById('barChart'), {{
        type: 'bar',
        data: {{
            labels: labels,
            datasets: [{{
                label: 'ns/day',
                data: values,
                backgroundColor: '#3498db'
            }}]
        }},
        options: {{
            responsive: true,
            indexAxis: 'y',
            plugins: {{
                legend: {{ display: false }}
            }},
            scales: {{
                x: {{ beginAtZero: true }}
            }}
        }}
    }});
}} catch(e) {{}}
</script>
</body>
</html>"""

        os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
        with open(output, "w") as f:
            f.write(html)
        print(f"Report written to {output}")
        return output

    @staticmethod
    def _fmt_time(seconds):
        if seconds is None:
            return "—"
        if seconds < 60:
            return f"{seconds:.1f}s"
        mins = int(seconds // 60)
        secs = seconds % 60
        return f"{mins}m {secs:.0f}s"

    @staticmethod
    def _env_to_html_rows(env):
        rows = ""
        if env.get("hostname"):
            rows += f"<tr><td>Compute Node</td><td>{env['hostname']}</td></tr>"
        if "cpu" in env:
            cpu = env["cpu"]
            parts = []
            if cpu.get("model"):
                parts.append(cpu["model"])
            if cpu.get("cores"):
                parts.append(f"{cpu['cores']} cores")
            if cpu.get("sockets"):
                parts.append(f"{cpu['sockets']} sockets")
            if parts:
                rows += f"<tr><td>CPU</td><td>{' — '.join(parts)}</td></tr>"
        if "gpu" in env and env["gpu"]:
            gpu_lines = []
            for g in env["gpu"]:
                if isinstance(g, dict) and g.get("name"):
                    line = g["name"]
                    if g.get("memory_mb"):
                        line += f" ({g['memory_mb']} MB)"
                    gpu_lines.append(line)
            if gpu_lines:
                rows += f"<tr><td>GPU</td><td>{'<br>'.join(gpu_lines)}</td></tr>"
        if "memory" in env:
            mem = env["memory"].get("total", "—")
            if mem != "—":
                try:
                    mb = int(mem.split()[0]) // 1024
                    rows += f"<tr><td>Memory</td><td>{mb} MB</td></tr>"
                except (ValueError, IndexError):
                    rows += f"<tr><td>Memory</td><td>{mem}</td></tr>"
        slurm = env.get("slurm", {})
        if slurm.get("SLURM_JOB_ID"):
            rows += f"<tr><td>SLURM Job</td><td>{slurm['SLURM_JOB_ID']}</td></tr>"
        if slurm.get("SLURM_NODELIST"):
            rows += f"<tr><td>Node List</td><td>{slurm['SLURM_NODELIST']}</td></tr>"
        if slurm.get("SLURM_CPUS_ON_NODE"):
            rows += f"<tr><td>CPUs on Node</td><td>{slurm['SLURM_CPUS_ON_NODE']}</td></tr>"
        if slurm.get("SLURM_NTASKS"):
            rows += f"<tr><td>SLURM Tasks</td><td>{slurm['SLURM_NTASKS']}</td></tr>"
        if env.get("mpi"):
            rows += f"<tr><td>MPI</td><td>{env['mpi']}</td></tr>"
        return rows

    def _generate_csv(self, report_file, output):
        report_data = self.collector.load_report(report_file)
        if not report_data:
            return None

        testcases = self.collector.extract_testcases(report_data)
        os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
        with open(output, "w", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["name", "result", "system", "partition", "environ",
                             "time_run", "time_total", "perf", "perf_unit",
                             "fail_reason", "num_tasks"])
            for tc in testcases:
                perf = tc.get("perfvalues", {})
                perf_val = ""
                perf_unit = ""
                if perf:
                    for k, v in perf.items():
                        perf_val = v.get("value", "")
                        perf_unit = v.get("unit", "")
                        break
                writer.writerow([
                    tc["name"], tc["result"], tc["system"], tc["partition"],
                    tc["environ"], tc.get("time_run"), tc.get("time_total"),
                    perf_val, perf_unit, tc.get("fail_reason", ""),
                    tc.get("num_tasks", ""),
                ])
        print(f"CSV written to {output}")
        return output

    def _generate_json_summary(self, report_file, output):
        report_data = self.collector.load_report(report_file)
        if not report_data:
            return None

        testcases = self.collector.extract_testcases(report_data)
        stats = self.collector.summary_stats(testcases)
        summary = {
            "stats": stats,
            "tests": testcases,
            "generated_at": datetime.now().isoformat(),
            "source": report_file,
        }
        os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
        with open(output, "w") as f:
            json.dump(summary, f, indent=2)
        print(f"JSON summary written to {output}")
        return output

    def compare(self, run_a, run_b, output):
        data_a = self.collector.load_report(run_a)
        data_b = self.collector.load_report(run_b)
        if not data_a or not data_b:
            return None

        testcases_a = self.collector.extract_testcases(data_a)
        testcases_b = self.collector.extract_testcases(data_b)
        a_map = {tc["name"]: tc for tc in testcases_a}
        b_map = {tc["name"]: tc for tc in testcases_b}

        rows = ""
        all_names = sorted(set(list(a_map.keys()) + list(b_map.keys())))
        for name in all_names:
            ta = a_map.get(name, {})
            tb = b_map.get(name, {})
            ra = ta.get("result", "—")
            rb = tb.get("result", "—")
            tra = self._fmt_time(ta.get("time_run"))
            trb = self._fmt_time(tb.get("time_run"))

            perfa = ta.get("perfvalues", {})
            perfb = tb.get("perfvalues", {})
            perf_compare = "—"
            for k in perfa:
                if k in perfb:
                    va = perfa[k].get("value") if isinstance(perfa[k], dict) else perfa[k]
                    vb = perfb[k].get("value") if isinstance(perfb[k], dict) else perfb[k]
                    if va and vb:
                        change = ((vb - va) / va) * 100
                        color = "#e74c3c" if abs(change) > 10 else "#27ae60"
                        perf_compare = f'<span style="color:{color}">{va:.2f} &rarr; {vb:.2f} ({change:+.1f}%)</span>'

            rows += f"""
            <tr>
                <td>{name}</td>
                <td>{ra}</td>
                <td>{rb}</td>
                <td>{tra}</td>
                <td>{trb}</td>
                <td>{perf_compare}</td>
            </tr>"""

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Continus Bench Comparison</title>
<style>
body {{ font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; background:#f5f6fa; color:#2c3e50; padding:20px; }}
.header {{ background:linear-gradient(135deg,#2c3e50,#34495e); color:white; padding:24px 32px; border-radius:8px; margin-bottom:20px; }}
.header h1 {{ font-size:1.6em; }}
table {{ width:100%; border-collapse:collapse; background:white; border-radius:8px; overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,0.1); }}
th {{ background:#34495e; color:white; padding:12px 16px; text-align:left; }}
td {{ padding:10px 16px; border-bottom:1px solid #ecf0f1; }}
tr:hover {{ background:#f8f9fa; }}
.footer {{ text-align:center; padding:20px; color:#95a5a6; font-size:0.8em; }}
</style>
</head>
<body>
<div class="header">
    <h1>Continus Bench Comparison</h1>
    <div class="meta">{os.path.basename(run_a)} vs {os.path.basename(run_b)}</div>
</div>
<table>
<tr>
    <th>Test</th>
    <th>Run A</th>
    <th>Run B</th>
    <th>Time A</th>
    <th>Time B</th>
    <th>Performance Change</th>
</tr>
{rows}
</table>
<div class="footer">Generated by Continus Bench &mdash; {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
</body>
</html>"""

        os.makedirs(os.path.dirname(output) or ".", exist_ok=True)
        with open(output, "w") as f:
            f.write(html)
        print(f"Comparison written to {output}")
        return output
