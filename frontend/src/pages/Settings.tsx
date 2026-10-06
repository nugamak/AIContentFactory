import { Languages, Stethoscope } from "lucide-react";
import { useState } from "react";
import { useDoctor, useSettingsView } from "../api/hooks";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, Callout, Card, Field, Segmented, SkeletonRows } from "../components/primitives";
import { Fill, QueryView } from "../components/states";
import { useToast } from "../components/Toast";
import { type Lang, LANGS, useI18n } from "../i18n";
import { en } from "../i18n/en";
import { ru } from "../i18n/ru";
import type { Tone } from "../lib/format";
import { useShowUpcoming } from "../lib/useUpcoming";

const DOCTOR_TONE: Record<string, Tone> = { OK: "ok", WARN: "warn", FAIL: "danger" };
const NATIVE: Record<Lang, string> = { ru: ru.meta.languageName, en: en.meta.languageName };

function Interface() {
  const { t, lang, setLang } = useI18n();
  const toast = useToast();
  const [upcoming, setUpcoming] = useShowUpcoming();
  return (
    <Card title={t.settings.interface} icon={<Languages />}>
      <Field label={t.settings.language} hint={t.settings.languageHint}>
        <Segmented
          name="ui-lang"
          label={t.settings.language}
          value={lang}
          options={LANGS.map((l) => ({ value: l, label: <span lang={l}>{NATIVE[l]}</span> }))}
          onChange={(next) => {
            setLang(next);
            toast("ok", (next === "ru" ? ru : en).settings.languageSaved, NATIVE[next]);
          }}
        />
      </Field>
      <Field label={t.settings.upcoming} hint={t.settings.upcomingHint}>
        <Segmented
          name="upcoming"
          label={t.settings.upcoming}
          value={upcoming ? "on" : "off"}
          options={[
            { value: "off", label: t.common.off },
            { value: "on", label: t.common.on },
          ]}
          onChange={(next) => setUpcoming(next === "on")}
        />
      </Field>
    </Card>
  );
}

function Doctor() {
  const { t } = useI18n();
  const x = t.settings;
  const [run, setRun] = useState(false);
  const doctor = useDoctor(run);
  return (
    <Card
      title={x.doctor}
      icon={<Stethoscope />}
      actions={
        <Button size="sm" onClick={() => (run ? void doctor.refetch() : setRun(true))} disabled={doctor.isFetching}>
          {doctor.isFetching ? x.checking : run ? x.runAgain : x.runChecks}
        </Button>
      }
      flush
    >
      {!run ? (
        <p className="faint" style={{ padding: 16, fontSize: "var(--fs-sm)" }}>
          <Fill text={x.doctorText} values={{ cmd: <code className="code" translate="no">factory doctor --quick</code> }} />
        </p>
      ) : (
        <QueryView query={doctor} loading={<div style={{ padding: 16 }}><SkeletonRows rows={8} /></div>}>
          {(d) => (
            <div translate="no">
              <div className="list-row">
                <Badge tone="ok">{d.summary.OK} OK</Badge>
                <Badge tone="warn">{d.summary.WARN} {x.warn}</Badge>
                <Badge tone="danger">{d.summary.FAIL} {x.fail}</Badge>
              </div>
              {d.checks.map((c) => (
                <div key={`${c.group}-${c.name}`} className="list-row" style={{ alignItems: "flex-start" }}>
                  <Badge tone={DOCTOR_TONE[c.status] ?? "neutral"}>{c.status}</Badge>
                  <span className="mono faint" style={{ width: 90, fontSize: "var(--fs-xs)", flex: "none" }}>{c.group}</span>
                  <div className="grow">
                    <div style={{ fontWeight: 500 }}>{c.name}</div>
                    <div className="faint" style={{ fontSize: "var(--fs-xs)", overflowWrap: "anywhere" }}>{c.detail}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </QueryView>
      )}
    </Card>
  );
}

export function SettingsPage() {
  const { t } = useI18n();
  const x = t.settings;
  const settings = useSettingsView();
  const code = (s: string) => <code className="code" translate="no">{s}</code>;
  return (
    <>
      <PageHeader title={x.title} description={x.description} />
      <div className="stack">
        <Interface />
        <div className="section-title" style={{ marginTop: "var(--s-2)" }}>
          <h2>{x.machine}</h2>
        </div>
        <Callout>
          <Fill text={x.machineNote} values={{ env: code(".env"), example: code("FACTORY_CPU_WORKERS=2") }} />
        </Callout>
        <QueryView query={settings} loading={<Card><SkeletonRows rows={8} /></Card>}>
          {(s) => (
            <div className="grid grid-2">
              {Object.entries(s).map(([section, values]) => (
                <Card key={section} title={(x.sections as Record<string, string>)[section] ?? section}>
                  <dl className="kv" translate="no">
                    {Object.entries(values).map(([k, v]) => (
                      <div key={k} style={{ display: "contents" }}>
                        <dt className="mono" style={{ fontSize: "var(--fs-xs)" }}>{k}</dt>
                        <dd className="mono" style={{ fontSize: "var(--fs-xs)" }}>{v === null ? "—" : String(v)}</dd>
                      </div>
                    ))}
                  </dl>
                </Card>
              ))}
            </div>
          )}
        </QueryView>
        <Doctor />
      </div>
    </>
  );
}
