import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import { Button } from "../components/primitives";
import { useI18n } from "../i18n";

export type ServerProfile = { id: string; origin: string; model: string; mode: "MOCK" };

// Only an origin is stored. Never navigate to it or submit pasted paths, credentials or query strings.
function canonicalOrigin(value: string) {
  if (typeof value !== "string" || value.length > 267) return null;
  const parsed = /^https:\/\/([a-z0-9.-]+)(?::([1-9]\d{0,4}))?\/?$/i.exec(value);
  const host = parsed?.[1]?.toLowerCase();
  const port = Number(parsed?.[2] ?? 443);
  if (!host || host.length > 253 || port > 65535) return null;
  const parts = host.split(".");
  if (parts.length < 2 || /^0x[0-9a-f]*$/.test(parts[parts.length - 1] ?? "") || !parts.every(part => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(part))) return null;
  if (/\.\d+$/.test(host) && (parts.length !== 4 ||
      !parts.every(part => /^(?:0|[1-9]\d{0,2})$/.test(part) && Number(part) <= 255))) return null;
  return "https://" + host + (port === 443 ? "" : ":" + port);
}

function validModel(value: string) {
  return typeof value === "string" && value.length <= 128 &&
    value.split("/").every(part => /^[a-z0-9][a-z0-9._-]*$/i.test(part));
}

export function validServer(server: ServerProfile) {
  return server?.mode === "MOCK" && /^[a-f0-9]{36}$/.test(server.id) &&
    canonicalOrigin(server.origin) !== null && validModel(server.model);
}

export function ServerIdentity({ server }: { server: ServerProfile }) {
  return <div className="export-meta" style={{ overflowWrap: "anywhere" }} translate="no">
    <strong>{server.model}</strong>
    <span>{server.origin}</span>
  </div>;
}

export const setupKey = (base: string) => ["muse-setup", base];

export function useConnectMuse(base: string, refresh: () => void) {
  return useMutation({ mutationKey: setupKey(base), retry: false,
    mutationFn: () => api(base + "/connect", "POST"), onSettled: refresh });
}

export function ServerProfileForm({ base, accountId, refresh, saved, cancel, text }: {
  base: string; accountId: string; refresh: () => void; saved?: (id: string) => void;
  cancel?: () => void; text?: (ru: string, en: string) => string;
}) {
  const { lang } = useI18n();
  const t = text ?? ((ru: string, en: string) => lang === "ru" ? ru : en);
  const [origin, setOrigin] = useState("https://video.example.invalid");
  const [model, setModel] = useState("demo/video-v1");
  const originOK = canonicalOrigin(origin) !== null;
  const modelOK = validModel(model);
  const create = useMutation({
    mutationKey: setupKey(base),
    onSettled: refresh,
    retry: false,
    mutationFn: async () => {
      const data = await api<{ account_id: string; server: ServerProfile }>(base + "/server", "POST", { origin, model });
      if (data.account_id !== accountId || !validServer(data.server) || data.server.model !== model ||
          canonicalOrigin(data.server.origin) !== canonicalOrigin(origin))
        throw new Error("SERVER_PROFILE_MISMATCH");
      return data.server.id;
    },
  });
  const submit = () => create.mutate(undefined, { onSuccess: saved });
  const failure = create.error instanceof ApiError ? create.error : null;
  return <div className="stack">
    <div className="export-grid">
      <div>
        <label>{t("Адрес сервера", "Server address")}
          <input className="input" value={origin} inputMode="url" autoComplete="off" spellCheck={false} autoFocus={!!cancel}
            aria-invalid={!originOK} aria-describedby="server-address-hint" disabled={create.isPending}
            onChange={e => { setOrigin(e.target.value); create.reset(); }} />
        </label>
        <small id="server-address-hint" className={originOK ? "field__hint" : "field__error"}>
          {t("HTTPS и домен или IPv4. Можно указать порт. Без пути, параметров и ключа.",
            "HTTPS domain or IPv4, optional port. Leave out paths, parameters and keys.")}
        </small>
      </div>
      <div>
        <label>{t("ID модели", "Model ID")}
          <input className="input" value={model} autoComplete="off" spellCheck={false} aria-invalid={!modelOK}
            aria-describedby="server-model-hint" disabled={create.isPending}
            onChange={e => { setModel(e.target.value); create.reset(); }} />
        </label>
        <small id="server-model-hint" className={modelOK ? "field__hint" : "field__error"}>
          {modelOK ? t("До 128 символов. Пример — demo/video-v1.", "Up to 128 characters, e.g. demo/video-v1.") :
            t("До 128 символов. Каждую часть через / начните с латинской буквы или цифры. Допустимы . _ -",
              "Up to 128 characters. Start each / section with a letter (A–Z) or digit. Also allowed . _ -")}
        </small>
      </div>
    </div>
    {create.isError && <span role="alert">{
      failure?.code === "MUSE_FFMPEG_REQUIRED" ? t("Для локального теста нужен FFmpeg. Проверьте установку.",
        "The offline test requires FFmpeg. Check the installation.") :
      failure?.code === "SERVER_PROBE_FAILED" ? t("Симулятор не подтвердил модель.", "The simulator could not verify the model.") :
      failure?.status === 422 ? t("Проверьте адрес и ID модели.", "Check the address and model ID.") :
      t("Сохранение не подтверждено. Проверьте список профилей.", "Save not confirmed. Check the profile list.")
    }</span>}
    <div className="row wrap">
      <Button variant="primary" className={cancel ? "hot" : undefined}
        disabled={!originOK || !modelOK || create.isPending} onClick={submit}>
        {t("Сохранить профиль", "Save profile")}
      </Button>
      {cancel && <Button disabled={create.isPending} onClick={cancel}>{t("Назад", "Back")}</Button>}
      <small>{t("Изменения сохраняются в новом профиле.", "Changes are saved as a new profile.")}</small>
    </div>
  </div>;
}
