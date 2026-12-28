import type { Message, Person, Ref } from "./types";

export function referenceRoles(t: Message): Record<string, string> {
  return {
    front: t("Анфас", "Face"), three_quarter: "¾", profile: t("Профиль", "Profile"),
    expression: t("Эмоция", "Expression"), full_body: t("В полный рост", "Full body"),
    wardrobe: t("Одежда", "Outfit"), environment: t("Локация", "Location"),
    prop: t("Предмет", "Prop"), style: t("Стиль", "Style"), motion: t("Камера", "Camera motion"),
    action: t("Действие", "Action"), voice: t("Голос", "Voice"), ambience: t("Звуковой фон", "Ambience"),
    first_frame: t("Первый кадр", "First frame"), last_frame: t("Последний кадр", "Last frame"),
  };
}

export function needsConsent(person: Person) {
  return person.person === "real" || person.references.some(r => r.role === "voice" || r.depicts_real_person);
}

// Matches the compiler's shot binding within a specific account and character revision.
export function referenceKey(characterId: string, ref: Ref) {
  return characterId + ":" + ref.role + ":" + ref.digest;
}
