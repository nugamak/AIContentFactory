import type { DirectorGroup, DirectorSettings, Message, ShotDirection } from "./types";

const groups: [DirectorGroup, [string, string]][] = [
  ["camera", ["Камера", "Camera"]],
  ["frame", ["Композиция", "Framing"]],
  ["light", ["Свет", "Lighting"]],
  ["performance", ["Игра персонажа", "Performance"]],
  ["edit", ["Монтаж", "Editing"]],
  ["world", ["Геометрия сцены", "Scene layout"]],
];

const textFields = [
  ["move_cue", ["Что запускает движение камеры", "Camera move trigger"]],
  ["focal_subject", ["Главный элемент кадра", "Subject of attention"]],
  ["light_source", ["Источник рисующего света", "Key light source"]],
  ["world_anchor", ["Неподвижный ориентир сцены", "Fixed scene landmark"]],
] as const;

export const directorWarnings: Record<string, [string, string]> = {
  DIRECTOR_PROFILE_UNVERIFIED: ["Режиссёрские указания доступны в локальных профилях. Для этого профиля они не добавлены.", "Director cues are available in local planning profiles. No cues were added to this profile."],
  DIRECTOR_SCENE_LINK_UNAVAILABLE: ["Связь требует предыдущего кадра с тем же местом.", "Continuity requires a previous shot at the same location."],
  DIRECTOR_AXIS_CONFLICT: ["Сторона оси отличается от предыдущей. Сохранена прежняя сторона. Для намеренной смены выберите переустановку оси.", "The requested axis side differs from the previous shot. The earlier side was kept. Choose re-establish for a deliberate change."],
  DIRECTOR_CAMERA_CUE_CONFLICT: ["Событие не добавлено к статичной камере или собственной инструкции.", "The trigger was omitted because the camera is fixed or has a custom direction."],
  DIRECTOR_LIGHT_CONFLICT: ["Источник или сторона света отличаются от предыдущего кадра. Сохранена предыдущая установка.", "The light source or side differs from the previous shot. The earlier setup was kept."],
  DIRECTOR_LIGHT_OVERRIDE: ["Собственная схема света имеет приоритет; она прерывает перенос света в следующий кадр.", "Custom lighting takes priority and ends lighting continuity into the next shot."],
  DIRECTOR_LIGHT_SOURCE_REQUIRED: ["Укажите источник, чтобы задать сторону рисующего света.", "Name a source to specify the side of the key light."],
  DIRECTOR_EDIT_HOLD_TOO_SHORT: ["Для паузы после реплики нужно не менее трёх секунд в кадре.", "The shot needs at least three seconds for a pause after dialogue."],
  DIRECTOR_WORLD_CONFLICT: ["Ориентир отличается от предыдущего кадра. Сохранён прежний ориентир.", "The landmark differs from the previous shot. The earlier landmark was kept."],
};

export function DirectorControls({ settings, direction, shotNumber, onSettings, onDirection, t }: {
  settings?: DirectorSettings | null;
  direction?: ShotDirection | null;
  shotNumber: number;
  onSettings: (value: DirectorSettings | null) => void;
  onDirection: (value: ShotDirection) => void;
  t: Message;
}) {
  const enabled = settings != null && settings.enabled !== false;
  const update = (patch: Partial<ShotDirection>) => onDirection({ ...direction, ...patch });
  return <details>
    <summary>{t("Режиссёрские указания", "Director cues")}</summary>
    <p>{t("Указания добавляются к промпту локальной раскадровки. Проверьте их действие на готовом видео.",
      "Cues are added to the local storyboard prompt. Check their effect in the finished video.")}</p>
    <label><span><input type="checkbox" checked={enabled} onChange={event => onSettings({
      strength: settings?.strength ?? "standard", disabled: settings?.disabled ?? [], enabled: event.target.checked,
    })}/>{" "}{t("Применять указания к раскадровке", "Apply cues to storyboard")}</span></label>
    {enabled && settings && <>
      <label>{t("Приоритет указаний", "Cue strength")}<select value={settings.strength}
        onChange={event => onSettings({ ...settings, strength: event.target.value as DirectorSettings["strength"] })}>
        <option value="subtle">{t("Необязательно", "Optional")}</option>
        <option value="standard">{t("Обычный", "Standard")}</option>
        <option value="strong">{t("Приоритетно", "High")}</option>
      </select></label>
      <fieldset><legend>{t("Группы указаний", "Cue groups")}</legend>
        <div className="creative-row">{groups.map(([group, label]) => <label key={group}><span>
          <input type="checkbox" checked={!settings.disabled.includes(group)} onChange={event => onSettings({
            ...settings,
            disabled: event.target.checked ? settings.disabled.filter(value => value !== group) : [...settings.disabled, group],
          })}/>{" "}{t(label[0], label[1])}
        </span></label>)}</div>
      </fieldset>
      <fieldset><legend>{t("Указания кадра", "Shot cues")} {shotNumber}</legend>
        {shotNumber > 1 && <label><span><input type="checkbox" checked={direction?.continues_scene ?? false}
          onChange={event => update({ continues_scene: event.target.checked })}/>{" "}
          {t("Продолжает предыдущий кадр в том же месте", "Continues the previous shot at the same location")}</span></label>}
        <div className="creative-grid">
          <label>{t("Сторона оси действия", "Action axis side")}<select value={direction?.axis ?? ""}
            onChange={event => update({ axis: (event.target.value || null) as ShotDirection["axis"] })}>
            <option value="">{t("По контексту кадра", "Use shot context")}</option>
            <option value="left">{t("Слева", "Left")}</option>
            <option value="right">{t("Справа", "Right")}</option>
            <option value="reestablish_left">{t("Заново установить слева", "Re-establish on the left")}</option>
            <option value="reestablish_right">{t("Заново установить справа", "Re-establish on the right")}</option>
          </select></label>
          {textFields.map(([key, label]) => <label key={key}>{t(label[0], label[1])}<input maxLength={100}
            value={direction?.[key] ?? ""} onChange={event => update({ [key]: event.target.value.trim() ? event.target.value : null })}/>
          </label>)}
          <label>{t("Сторона рисующего света", "Key light side")}<select value={direction?.light_side ?? ""}
            onChange={event => update({ light_side: (event.target.value || null) as ShotDirection["light_side"] })}>
            <option value="">{t("Не задана", "Unspecified")}</option>
            <option value="left">{t("Слева", "Left")}</option>
            <option value="right">{t("Справа", "Right")}</option>
            <option value="front">{t("Спереди", "Front")}</option>
            <option value="back">{t("Сзади", "Back")}</option>
          </select></label>
        </div>
        <div className="creative-row">
          <label><span><input type="checkbox" checked={direction?.animate_performance ?? false}
            onChange={event => update({ animate_performance: event.target.checked })}/>{" "}{t("Естественная мимика и дыхание", "Natural expression and breathing")}</span></label>
          <label><span><input type="checkbox" checked={direction?.hold_after_line ?? false}
            onChange={event => update({ hold_after_line: event.target.checked })}/>{" "}{t("Пауза после реплики", "Hold after dialogue")}</span></label>
        </div>
      </fieldset>
    </>}
  </details>;
}
