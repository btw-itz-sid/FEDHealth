import { downloadFile } from '@/lib/format';
import { printableReport, reportCsv, type ResearchReport } from '@/lib/assessment-report';

export default function ReportDownloads({ report, name = 'fedhealth-research-report' }: { report: ResearchReport; name?: string }) {
  return <div className="flex flex-wrap gap-2" aria-label="Export research report">
    <button type="button" className="btn-secondary text-xs" onClick={() => downloadFile(`${name}.csv`, reportCsv(report), 'text/csv;charset=utf-8')}>Export CSV</button>
    <button type="button" className="btn-secondary text-xs" onClick={() => downloadFile(`${name}.json`, JSON.stringify(report,null,2), 'application/json')}>Export JSON</button>
    <button type="button" className="btn-secondary text-xs" onClick={() => downloadFile(`${name}.html`, printableReport(report), 'text/html;charset=utf-8')}>Printable report</button>
    <p className="text-xs text-[var(--color-text-muted)] w-full">Open the printable report to print or save it as PDF. Exports stay on your device; they include the measurements and model versions.</p>
  </div>;
}
