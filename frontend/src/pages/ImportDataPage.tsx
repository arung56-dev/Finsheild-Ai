import React, { useState } from "react";
import { AlertCircle, CheckCircle2, FileSpreadsheet, Upload } from "lucide-react";
import { apiRequest } from "../services/api";
import { useDemo } from "../contexts/DemoContext";

interface ImportResponse {
  dry_run: boolean;
  dataset: "accounts" | "transactions";
  data_source: string;
  total_rows: number;
  valid_rows: number;
  imported_rows: number;
  stubs_created?: number;
  error_count: number;
  errors: { row_number: number; error: string; raw: Record<string, unknown> }[];
  preview: Record<string, unknown>[];
}

export const ImportDataPage: React.FC = () => {
  const { triggerRefresh } = useDemo();
  const [dataset, setDataset] = useState<"transactions" | "accounts">("transactions");
  const [dataSource, setDataSource] = useState("partner_bank_csv");
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [mappingText, setMappingText] = useState("");
  const [dryRun, setDryRun] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ImportResponse | null>(null);

  const handleFilePick = (picked: File | null) => {
    setFile(picked);
    setResult(null);
    setError(null);
  };

  const submitImport = async (runDry: boolean) => {
    if (!file) {
      setError("Please select or drop a CSV file first.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      if (mappingText.trim()) {
        formData.append("column_mapping", mappingText.trim());
      }
      const params = new URLSearchParams({
        dry_run: String(runDry),
        data_source: dataSource.trim() || "csv_import",
      });
      const res = await apiRequest<ImportResponse>(`/api/import/${dataset}?${params.toString()}`, {
        method: "POST",
        body: formData,
      });
      setResult(res);
      if (!runDry && res.imported_rows > 0) {
        triggerRefresh();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Import failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-white flex items-center gap-2">
          <FileSpreadsheet className="w-5 h-5 text-[#38BDF8]" />
          Bulk Data Import (CSV)
        </h1>
        <p className="text-xs text-slate-400 mt-1">
          Stream-validate up to 10 MB / 100,000 rows, auto-create cross-bank external stubs, preview
          errors, and trigger detection
        </p>
      </div>

      <div className="panel-surface p-6 space-y-5">
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
          <div>
            <label className="block text-slate-300 mb-1" htmlFor="import-dataset">
              Target Dataset
            </label>
            <select
              id="import-dataset"
              value={dataset}
              onChange={(e) => setDataset(e.target.value as "transactions" | "accounts")}
              className="w-full px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-white"
            >
              <option value="transactions">Transactions CSV</option>
              <option value="accounts">Accounts CSV</option>
            </select>
          </div>

          <div>
            <label className="block text-slate-300 mb-1" htmlFor="import-source">
              Data Source Label
            </label>
            <input
              id="import-source"
              type="text"
              value={dataSource}
              onChange={(e) => setDataSource(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-white"
              placeholder="e.g. partner_bank_csv"
            />
          </div>

          <div>
            <label className="block text-slate-300 mb-1" htmlFor="import-mapping">
              Column Mapping JSON (optional)
            </label>
            <input
              id="import-mapping"
              type="text"
              value={mappingText}
              onChange={(e) => setMappingText(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-[#0B1220] border border-slate-700 text-white font-mono"
              placeholder='{"sender_account_id":"from_acct"}'
            />
          </div>
        </div>

        {/* Drop Zone */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            const dropped = e.dataTransfer.files?.[0] ?? null;
            handleFilePick(dropped);
          }}
          className={`border-2 border-dashed rounded-xl p-8 text-center transition-colors ${
            dragOver ? "border-[#38BDF8] bg-[#38BDF8]/10" : "border-slate-700 bg-[#0B1220]/70"
          }`}
        >
          <Upload className="w-7 h-7 text-[#38BDF8] mx-auto mb-2" />
          <div className="text-sm font-medium text-slate-200">
            {file
              ? `${file.name} (${(file.size / 1024).toFixed(1)} KB)`
              : "Drag and drop a CSV file here, or browse"}
          </div>
          <div className="text-xs text-slate-400 mt-1">
            Expected{" "}
            {dataset === "transactions"
              ? "columns: sender_account_id, receiver_account_id, amount, tx_type, channel, location, timestamp"
              : "columns: id, upi_id, holder_name, account_type, home_location, visibility, bank_code"}
          </div>
          <label className="inline-block mt-3 px-4 py-1.5 rounded-lg bg-[#172235] hover:bg-[#1E2D45] border border-slate-700 text-xs text-slate-200 cursor-pointer">
            Select CSV File
            <input
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => handleFilePick(e.target.files?.[0] ?? null)}
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
            <input
              type="checkbox"
              checked={dryRun}
              onChange={(e) => setDryRun(e.target.checked)}
              className="accent-[#38BDF8]"
            />
            Dry-run preview first (validate without writing to database)
          </label>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={loading || !file}
              onClick={() => submitImport(true)}
              className="px-4 py-2 rounded-lg bg-[#172235] hover:bg-[#1E2D45] disabled:opacity-50 border border-slate-700 text-xs font-semibold text-slate-200"
            >
              {loading ? "Validating..." : "Validate (Dry Run)"}
            </button>
            <button
              type="button"
              disabled={loading || !file}
              onClick={() => submitImport(dryRun)}
              className="px-4 py-2 rounded-lg bg-[#38BDF8] hover:bg-sky-400 disabled:opacity-50 text-[#0B1220] text-xs font-semibold"
            >
              {loading ? "Processing..." : dryRun ? "Run Preview" : "Commit Import"}
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
            <div className="panel-surface p-3.5">
              <div className="text-[11px] text-slate-400">Mode</div>
              <div className="text-sm font-bold text-white mt-0.5">
                {result.dry_run ? "Dry Run Preview" : "Committed"}
              </div>
            </div>
            <div className="panel-surface p-3.5">
              <div className="text-[11px] text-slate-400">Total Rows</div>
              <div className="font-mono text-lg font-bold text-white mt-0.5">
                {result.total_rows}
              </div>
            </div>
            <div className="panel-surface p-3.5">
              <div className="text-[11px] text-slate-400">Valid Rows</div>
              <div className="font-mono text-lg font-bold text-emerald-400 mt-0.5">
                {result.valid_rows}
              </div>
            </div>
            <div className="panel-surface p-3.5">
              <div className="text-[11px] text-slate-400">Imported</div>
              <div className="font-mono text-lg font-bold text-sky-300 mt-0.5">
                {result.imported_rows}
              </div>
            </div>
            <div className="panel-surface p-3.5">
              <div className="text-[11px] text-slate-400">Validation Errors</div>
              <div className="font-mono text-lg font-bold text-red-400 mt-0.5">
                {result.error_count}
              </div>
            </div>
          </div>

          {result.preview.length > 0 && (
            <div className="panel-surface p-5 space-y-3">
              <div className="text-sm font-semibold text-white flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                Preview (First {result.preview.length} Valid Rows)
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      {Object.keys(result.preview[0]).map((col) => (
                        <th key={col} className="py-2 pr-4 font-medium">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {result.preview.map((row, idx) => (
                      <tr key={idx}>
                        {Object.values(row).map((val, cIdx) => (
                          <td key={cIdx} className="py-2 pr-4 font-mono text-slate-200">
                            {String(val ?? "")}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {result.errors.length > 0 && (
            <div className="panel-surface p-5 space-y-3 border-red-500/30">
              <div className="text-sm font-semibold text-red-300 flex items-center gap-2">
                <AlertCircle className="w-4 h-4" />
                Per-Row Validation Errors ({result.error_count})
              </div>
              <div className="overflow-x-auto max-h-64">
                <table className="w-full text-left text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-2 pr-4">Row #</th>
                      <th className="py-2 pr-4">Error</th>
                      <th className="py-2">Raw Data</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {result.errors.map((err, i) => (
                      <tr key={i}>
                        <td className="py-2 pr-4 font-mono text-red-300">{err.row_number}</td>
                        <td className="py-2 pr-4 text-slate-200">{err.error}</td>
                        <td className="py-2 font-mono text-[11px] text-slate-400">
                          {JSON.stringify(err.raw)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
