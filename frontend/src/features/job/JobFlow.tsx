import { useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  ApiError,
  type ConfigOut,
  type JobStatus,
} from "../../api/client";
import type { StepId } from "../../steps";
import type { LocationSelection } from "../location/LocationStep";
import UploadPanel from "../upload/UploadPanel";
import type { UploadOut } from "../upload/api";
import { bundleUrl, errorText, fileUrl, jobApi, type JobApi } from "./api";
import { parseReport, type ReportSummary } from "./report";
import {
  defaultForm,
  MAX_YEAR,
  MIN_YEAR,
  PRODUCTS,
  relevantOptions,
  roundSum,
  validate,
  WEIGHT_SUM_TOLERANCE,
  weightsSum,
  yearCount,
  type Form,
  type OptionsForm,
  type Product,
} from "./request";

export const POLL_MS = 1500;
const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];
const isTerminal = (s: JobStatus["state"]) =>
  s === "succeeded" || s === "failed" || s === "expired";

interface Props {
  /** The current step; this component draws only the steps product … download. */
  step: StepId;
  /** The location step's selection. */
  selection: LocationSelection;
  onNavigate?: (step: StepId) => void;
  /** Job calls; tests pass a mock. */
  jobs?: JobApi;
  loadConfig?: () => Promise<ConfigOut>;
  upload?: (file: File) => Promise<UploadOut>;
  pollMs?: number;
  now?: () => Date;
}

function selectionText(sel: LocationSelection): string {
  if (!sel) return "No location chosen yet.";
  if (sel.mode === "station")
    return `Station ${sel.station.name} (${sel.station.id}), station data.`;
  return `Point ${sel.lat}, ${sel.lon}, reanalysis data.`;
}

export default function JobFlow({
  step,
  selection,
  onNavigate,
  jobs = jobApi,
  loadConfig = api.config,
  upload,
  pollMs = POLL_MS,
  now = () => new Date(),
}: Props) {
  const [config, setConfig] = useState<ConfigOut | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [uploaded, setUploaded] = useState<UploadOut | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [status, setStatus] = useState<JobStatus | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);
  const [report, setReport] = useState<ReportSummary | null>(null);
  const [reportFailed, setReportFailed] = useState(false);
  // The id of the job being shown, set by `run()` before the state: a stale tick compares to it.
  const currentJob = useRef<string | null>(null);
  // Latest props for the effects, without re-running them.
  const latest = useRef({ loadConfig, now, jobs });
  useEffect(() => {
    latest.current = { loadConfig, now, jobs };
  });

  useEffect(() => {
    let live = true;
    latest.current
      .loadConfig()
      .then((c) => {
        if (!live) return;
        setConfig(c);
        setForm(defaultForm(c.defaults, latest.current.now()));
      })
      .catch((e: unknown) => live && setConfigError(errorText(e)));
    return () => {
      live = false;
    };
  }, []);

  // Poll the job until it succeeds, fails or expires; stop on unmount.
  useEffect(() => {
    if (!jobId) return;
    let live = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      try {
        const s = await latest.current.jobs.job(jobId);
        if (!live) return;
        // A tick of a previous job can resolve after `run()` started the next one but before
        // this effect is cleaned up: `currentJob` already names the new job, so drop it.
        if (jobId !== currentJob.current) return;
        setStatus(s);
        setPollError(null);
        if (isTerminal(s.state)) return;
      } catch (e) {
        if (!live || jobId !== currentJob.current) return;
        setPollError(errorText(e));
        if (e instanceof ApiError && (e.status === 404 || e.status === 410))
          return;
      }
      timer = setTimeout(() => void tick(), pollMs);
    };
    void tick();
    return () => {
      live = false;
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [jobId, pollMs]);

  // The report summary, once the job has succeeded.
  const succeeded = status?.state === "succeeded";
  useEffect(() => {
    if (!jobId || !succeeded) return;
    let live = true;
    latest.current.jobs
      .report(jobId)
      .then((r) => {
        if (!live) return;
        const parsed = parseReport(r);
        setReport(parsed);
        setReportFailed(parsed === null);
      })
      .catch(() => {
        if (!live) return;
        setReport(null);
        setReportFailed(true);
      });
    return () => {
      live = false;
    };
  }, [jobId, succeeded]);

  const check = useMemo(
    () =>
      config && form
        ? validate(form, selection, uploaded?.upload_id ?? null, config)
        : null,
    [config, form, selection, uploaded],
  );

  if (step === "location" || step === "stations") return null;
  if (configError)
    return <p role="alert">Could not load the settings: {configError}</p>;
  if (!config || !form || !check) return <p role="status">Loading…</p>;

  const f = form;
  // Any change to the form makes an old "job not started" message stale.
  const edit = (patch: Partial<Form>) => {
    setSubmitError(null);
    setForm({ ...f, ...patch });
  };
  const editOpt = (patch: Partial<OptionsForm>) =>
    edit({ options: { ...f.options, ...patch } });
  const onUpload = (u: UploadOut | null) => {
    setSubmitError(null);
    setUploaded(u);
  };
  const years = yearCount(f);
  const weightNames = Object.keys(config.defaults.tmy_weights);
  const wSum = weightsSum(f.options.weights, weightNames);

  async function run() {
    if (!check?.request) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const created = await jobs.createJob(check.request);
      setStatus(null);
      setPollError(null);
      setReport(null);
      setReportFailed(false);
      currentJob.current = created.job_id;
      setJobId(created.job_id);
      onNavigate?.("progress");
    } catch (e) {
      setSubmitError(errorText(e));
    } finally {
      setSubmitting(false);
    }
  }

  const messages = (
    <>
      {check.errors.length > 0 && (
        <ul role="alert">
          {check.errors.map((m) => (
            <li key={m}>{m}</li>
          ))}
        </ul>
      )}
      {check.warnings.map((m) => (
        <p key={m} role="status">
          Warning: {m}
        </p>
      ))}
    </>
  );

  if (step === "product") {
    return (
      <section aria-label="Product">
        <fieldset>
          <legend>Product</legend>
          {PRODUCTS.map((p) => (
            <div key={p.id}>
              <label>
                <input
                  type="radio"
                  name="product"
                  value={p.id}
                  checked={f.product === p.id}
                  onChange={() => edit({ product: p.id as Product })}
                />{" "}
                {p.label}
              </label>
              <small> {p.help}</small>
            </div>
          ))}
        </fieldset>
        {f.product === "ddy_upload" && (
          <UploadPanel
            maxBytes={config.limits.upload_max_bytes}
            value={uploaded}
            onChange={onUpload}
            upload={upload}
          />
        )}
      </section>
    );
  }

  if (step === "options") {
    const rel = relevantOptions(f.product);
    return (
      <section aria-label="Date range and options">
        {f.product === "amy" && (
          <fieldset>
            <legend>Dates (local standard time, inclusive)</legend>
            <label>
              First day{" "}
              <input
                type="date"
                value={f.amyStart}
                onChange={(e) => edit({ amyStart: e.target.value })}
              />
            </label>{" "}
            <label>
              Last day{" "}
              <input
                type="date"
                value={f.amyEnd}
                onChange={(e) => edit({ amyEnd: e.target.value })}
              />
            </label>
            <p>
              <small>
                At most {config.limits.amy_max_years} calendar years.
              </small>
            </p>
          </fieldset>
        )}
        {(f.product === "tmy" || f.product === "ddy") && (
          <fieldset>
            <legend>Years of source data (calendar years, inclusive)</legend>
            <label>
              First year{" "}
              <input
                type="number"
                min={MIN_YEAR}
                max={MAX_YEAR}
                step={1}
                value={f.startYear}
                onChange={(e) => edit({ startYear: e.target.value })}
              />
            </label>{" "}
            <label>
              Last year{" "}
              <input
                type="number"
                min={MIN_YEAR}
                max={MAX_YEAR}
                step={1}
                value={f.endYear}
                onChange={(e) => edit({ endYear: e.target.value })}
              />
            </label>
            <p>
              <small>
                {years !== null && years > 0 ? `${years} years. ` : ""}Default:
                the last 15 complete years. At most{" "}
                {f.product === "tmy"
                  ? config.limits.tmy_max_years
                  : config.limits.ddy_max_years}{" "}
                years, at least {config.limits.tmy_min_years}.
              </small>
            </p>
          </fieldset>
        )}
        {f.product === "ddy_upload" && (
          <p>The date range comes from the uploaded file.</p>
        )}
        <fieldset>
          <legend>Options</legend>
          {rel.gaps && (
            <>
              <label>
                Short gap (hours, interpolated){" "}
                <input
                  type="number"
                  value={f.options.shortGapHours}
                  onChange={(e) => editOpt({ shortGapHours: e.target.value })}
                />
              </label>{" "}
              <label>
                Maximum fill share (0–1){" "}
                <input
                  type="number"
                  step="0.01"
                  value={f.options.maxFillShare}
                  onChange={(e) => editOpt({ maxFillShare: e.target.value })}
                />
              </label>
            </>
          )}
          {rel.weights && (
            <fieldset>
              <legend>TMY weights (must sum to 1)</legend>
              {Object.entries(f.options.weights).map(([k, v]) => (
                <label key={k}>
                  {k}{" "}
                  <input
                    type="number"
                    step="0.01"
                    aria-label={`Weight ${k}`}
                    value={v}
                    onChange={(e) =>
                      editOpt({
                        weights: { ...f.options.weights, [k]: e.target.value },
                      })
                    }
                  />{" "}
                </label>
              ))}
              <p aria-label="Weight sum">
                Sum: {wSum === null ? "?" : roundSum(wSum)}{" "}
                {wSum !== null && Math.abs(wSum - 1) <= WEIGHT_SUM_TOLERANCE
                  ? "(OK)"
                  : "(must be 1)"}
              </p>
            </fieldset>
          )}
          {rel.percentiles && (
            <>
              <label>
                Cooling percentiles{" "}
                <input
                  value={f.options.cooling}
                  onChange={(e) => editOpt({ cooling: e.target.value })}
                />
              </label>{" "}
              <label>
                Heating percentiles{" "}
                <input
                  value={f.options.heating}
                  onChange={(e) => editOpt({ heating: e.target.value })}
                />
              </label>{" "}
              <label>
                Clearness (0–1.2){" "}
                <input
                  type="number"
                  step="0.01"
                  value={f.options.clearness}
                  onChange={(e) => editOpt({ clearness: e.target.value })}
                />
              </label>
            </>
          )}
        </fieldset>
        {messages}
      </section>
    );
  }

  if (step === "run") {
    const product = PRODUCTS.find((p) => p.id === f.product)!;
    return (
      <section aria-label="Run">
        <h3>Summary</h3>
        <ul>
          <li>Product: {product.label}</li>
          {f.product === "ddy_upload" ? (
            <li>
              File:{" "}
              {uploaded
                ? `${uploaded.site.name || "(unnamed)"}, years ${uploaded.years.join(", ")}`
                : "none uploaded"}
            </li>
          ) : (
            <>
              <li>Location: {selectionText(selection)}</li>
              <li>
                Period:{" "}
                {f.product === "amy"
                  ? `${f.amyStart} to ${f.amyEnd}`
                  : `${f.startYear} to ${f.endYear}`}
              </li>
            </>
          )}
        </ul>
        {uploaded?.typical.is_typical && f.product === "ddy_upload" && (
          <p role="alert">
            <strong>Warning: typical-year file.</strong> Design days from a
            typical year understate extremes.
          </p>
        )}
        {messages}
        {submitError && (
          <p role="alert">The job was not started: {submitError}</p>
        )}
        <button
          type="button"
          disabled={!check.request || submitting}
          onClick={() => void run()}
        >
          {submitting ? "Starting…" : "Run"}
        </button>
      </section>
    );
  }

  // progress and download share the job state
  const files = status?.files ?? [];
  const warnings = report?.warnings.length
    ? report.warnings
    : (status?.warnings ?? []);

  if (step === "progress") {
    if (!jobId) return <p>No job has been started. Use the Run step.</p>;
    return (
      <section aria-label="Progress">
        <p>Job {jobId}</p>
        {status ? (
          <>
            <p role="status">
              State: {status.state}
              {status.stage ? `, ${status.stage}` : ""}
            </p>
            <progress aria-label="Job progress" max={1} value={status.progress}>
              {Math.round(status.progress * 100)}%
            </progress>{" "}
            {Math.round(status.progress * 100)}%
          </>
        ) : (
          <p role="status">Waiting for the first status…</p>
        )}
        {pollError && (
          <p role="alert">Could not read the job status: {pollError}</p>
        )}
        {status?.state === "failed" && (
          <p role="alert">Job failed: {status.error ?? "no reason given"}</p>
        )}
        {status?.state === "expired" && (
          <p role="alert">The files of this job have expired.</p>
        )}
        {succeeded && (
          <p>
            Done.{" "}
            <button type="button" onClick={() => onNavigate?.("download")}>
              Go to downloads
            </button>
          </p>
        )}
      </section>
    );
  }

  // download
  if (!jobId || !status) return <p>No finished job yet. Use the Run step.</p>;
  return (
    <section aria-label="Download">
      {status.state === "failed" && (
        <p role="alert">Job failed: {status.error ?? "no reason given"}</p>
      )}
      {status.state === "expired" && (
        <p role="alert">The files of this job have expired.</p>
      )}
      {!isTerminal(status.state) && (
        <p role="status">The job is still {status.state}.</p>
      )}
      {succeeded && (
        <>
          <h3>Files</h3>
          <ul>
            {files.map((file) => (
              <li key={file.name}>
                <a href={fileUrl(jobId, file.name)} download>
                  {file.name}
                </a>{" "}
                ({Math.ceil(file.size_bytes / 1024)} KB)
              </li>
            ))}
          </ul>
          <p>
            <a href={bundleUrl(jobId)} download>
              Download everything (zip)
            </a>
          </p>
          <h3>Report summary</h3>
          {warnings.length > 0 ? (
            <ul aria-label="Warnings">
              {warnings.map((w) => (
                <li key={`${w.code}:${w.message}`}>{w.message}</li>
              ))}
            </ul>
          ) : (
            <p>No warnings.</p>
          )}
          {reportFailed && (
            <p role="status">Summary unavailable, see report.md.</p>
          )}
          {report && (report.siteName || report.mode) && (
            <p>
              {report.siteName ? `Site: ${report.siteName}` : ""}
              {report.siteName && report.mode ? ", " : ""}
              {report.mode ? `data mode: ${report.mode}` : ""}.
            </p>
          )}
          {report && report.tmyMonths.length > 0 && (
            <p>
              TMY months (source year):{" "}
              {report.tmyMonths
                .map((m) => `${MONTHS[m.month - 1] ?? m.month} ${m.sourceYear}`)
                .join(", ")}
            </p>
          )}
          {report && report.excludedMonths.length > 0 && (
            <p>
              Excluded months (too much filled data):{" "}
              {report.excludedMonths
                .map(
                  (m) =>
                    `${MONTHS[m.month - 1] ?? m.month} ${m.year} (${Math.round(m.filledShare * 100)}% filled)`,
                )
                .join(", ")}
            </p>
          )}
          {report && report.licensing && (
            <>
              <h4>Data licensing</h4>
              {report.licensing.switchedToReanalysis ? (
                <>
                  {report.licensing.restricted.length > 0 ? (
                    <>
                      <p role="status">
                        This station is outside the US and, in the delivered
                        period, has observations whose data licence does not
                        allow use here. The whole run was switched to reanalysis
                        mode (ERA5 and NASA POWER); no station observation was
                        used.
                      </p>
                      <ul aria-label="Licence restricted hours">
                        {report.licensing.restricted.map((r) => (
                          <li key={r.variable}>
                            {r.variable}: {r.hours} hours with restricted values
                          </li>
                        ))}
                      </ul>
                    </>
                  ) : (
                    <p role="status">
                      This station is outside the US. This version of MeteoMan
                      uses no GHCNh observations from stations outside the US.
                      The whole run was made in reanalysis mode (ERA5 and NASA
                      POWER); no station observation was used.
                    </p>
                  )}
                </>
              ) : (
                report.licensing.nonUsRule && (
                  <p>
                    This station is outside the US. Every observation in the
                    delivered period comes from an open-access or CC BY source,
                    so station mode was kept.
                  </p>
                )
              )}
              {report.licensing.excluded357.length > 0 && (
                <ul aria-label="Excluded source 357 hours">
                  {report.licensing.excluded357.map((r) => (
                    <li key={r.variable}>
                      {r.variable}: {r.hours} hours from source 357 (CC BY-NC)
                      not used
                    </li>
                  ))}
                </ul>
              )}
              {report.licensing.ccByProviders.length > 0 && (
                <p>
                  CC BY providers:{" "}
                  {report.licensing.ccByProviders
                    .map((p) => `${p.name} (${p.code})`)
                    .join("; ")}
                </p>
              )}
            </>
          )}
          {report && report.sources.length > 0 && (
            <>
              <h4>Data sources and attribution</h4>
              <ul aria-label="Attribution">
                {report.sources.map((s) => (
                  <li key={s.name}>
                    {s.name} ({s.licence}): {s.attribution}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
    </section>
  );
}
