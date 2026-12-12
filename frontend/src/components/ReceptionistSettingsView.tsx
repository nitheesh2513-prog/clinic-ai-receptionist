import { useEffect, useState, type FormEvent } from "react";
import { fetchClinicConfig, saveClinicConfig } from "../services/clinicApi";
import type { ClinicConfig, SupportedLanguage } from "../types/clinic";

interface Props {
  clinicId: string;
  apiToken: string;
}

export function ReceptionistSettingsView({ clinicId, apiToken }: Props) {
  const [config, setConfig] = useState<ClinicConfig | null>(null);
  const [receptionistName, setReceptionistName] = useState("");
  const [greetingStyle, setGreetingStyle] = useState("");
  const [toneTraits, setToneTraits] = useState("");
  const [languages, setLanguages] = useState<SupportedLanguage[]>(["ta", "ta-en", "en"]);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setError(null);
    setStatus(null);
    fetchClinicConfig(clinicId, apiToken)
      .then((data) => {
        setConfig(data);
        setReceptionistName(data.personality.receptionist_name ?? "");
        setGreetingStyle(data.personality.greeting_style ?? "");
        setToneTraits(data.personality.tone_traits.join(", "));
        setLanguages(data.personality.supported_languages);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load clinic config.");
      });
  }, [clinicId, apiToken]);

  const toggleLanguage = (lang: SupportedLanguage) => {
    setLanguages((prev) =>
      prev.includes(lang) ? prev.filter((l) => l !== lang) : [...prev, lang]
    );
  };

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    if (!config) return;
    setError(null);
    setStatus(null);
    if (languages.length === 0) {
      setError("Select at least one supported language.");
      return;
    }
    setBusy(true);
    try {
      const updated = await saveClinicConfig(
        {
          ...config,
          personality: {
            ...config.personality,
            receptionist_name: receptionistName.trim() || null,
            greeting_style: greetingStyle.trim() || null,
            tone_traits: toneTraits
              .split(",")
              .map((t) => t.trim())
              .filter(Boolean),
            supported_languages: languages,
          },
        },
        apiToken
      );
      setConfig(updated);
      setStatus("AI Receptionist personality saved.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <h2 className="text-lg font-semibold text-slate-900">AI Receptionist Settings</h2>

      <div className="rounded-xl border border-teal-200 bg-teal-50 p-3.5 text-xs text-teal-900">
        Healthcare safety boundaries (no diagnosis, no prescriptions, emergency escalation) are
        enforced by the backend and cannot be disabled from the dashboard.
      </div>

      {error && <p className="rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-700">{error}</p>}
      {status && (
        <p className="rounded-md bg-emerald-50 px-3 py-2 text-xs text-emerald-700">{status}</p>
      )}

      {config && (
        <form
          onSubmit={handleSave}
          className="rounded-xl border border-slate-200 bg-white p-5 space-y-4 text-sm"
        >
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <label className="block">
              <span className="text-xs font-medium text-slate-600">Receptionist Display Name</span>
              <input
                value={receptionistName}
                onChange={(e) => setReceptionistName(e.target.value)}
                placeholder="e.g., Ananya"
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5"
              />
            </label>
            <label className="block">
              <span className="text-xs font-medium text-slate-600">Speaking Style / Tone Traits</span>
              <input
                value={toneTraits}
                onChange={(e) => setToneTraits(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5"
              />
            </label>
          </div>

          <label className="block">
            <span className="text-xs font-medium text-slate-600">Custom Greeting Style</span>
            <input
              value={greetingStyle}
              onChange={(e) => setGreetingStyle(e.target.value)}
              placeholder="Optional clinic-specific greeting"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5"
            />
          </label>

          <div>
            <span className="text-xs font-medium text-slate-600">Supported Languages</span>
            <div className="mt-1.5 flex gap-4 text-xs">
              {(["ta", "ta-en", "en"] as SupportedLanguage[]).map((lang) => (
                <label key={lang} className="inline-flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={languages.includes(lang)}
                    onChange={() => toggleLanguage(lang)}
                  />
                  {lang === "ta" ? "Tamil (ta)" : lang === "ta-en" ? "Tanglish (ta-en)" : "English (en)"}
                </label>
              ))}
            </div>
          </div>

          <button
            type="submit"
            disabled={busy}
            className="rounded-md bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {busy ? "Saving..." : "Save Receptionist Settings"}
          </button>
        </form>
      )}
    </div>
  );
}
