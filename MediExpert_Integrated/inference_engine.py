"""MediExpert - محرك الاستدلال القائم على القواعد.

يقارن الأعراض التي اختارها المستخدم بالأعراض المسجلة في قاعدة المعرفة،
ويعيد الحالات المتطابقة مع تفسير قابل للعرض في الواجهة.
هذا محرك تعليمي وليس أداة تشخيص طبي.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Iterable

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_KB_PATH = BASE_DIR / "data" / "mediexpert_knowledge_base_ar.json"

# قائمة أمان أولية فقط وليست شاملة. يجب ألا يعتمد المستخدم على النظام
# لتحديد ما إذا كانت الحالة طارئة أم لا.
URGENT_PHRASES = (
    "ضيق تنفس شديد", "صعوبة شديدة في التنفس", "لا يستطيع التنفس",
    "ألم صدر شديد", "ألم صدر مستمر", "ألم شديد في الصدر",
    "فقدان الوعي", "إغماء", "زرقة الشفاه", "سعال مصحوب بدم",
    "قيء دموي", "نزيف شديد", "ارتباك مفاجئ", "ضعف مفاجئ",
    "صداع مفاجئ شديد", "تشنجات",
)


def normalize_arabic(value: str) -> str:
    """تطبيع النص العربي لتقليل اختلافات الكتابة والتشكيل."""
    value = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    value = re.sub(r"[\u064B-\u065F\u0670]", "", value)  # إزالة التشكيل
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    value = value.replace("ى", "ي").replace("ة", "ه")
    value = re.sub(r"\s+", " ", value)
    return value


class InferenceEngine:
    """تحميل قاعدة المعرفة وتشغيل مطابقة الأعراض والقواعد العامة."""

    def __init__(self, knowledge_base_path: str | Path = DEFAULT_KB_PATH):
        self.knowledge_base_path = Path(knowledge_base_path)
        if not self.knowledge_base_path.is_file():
            raise FileNotFoundError(
                f"لم يتم العثور على قاعدة المعرفة: {self.knowledge_base_path}\n"
                "تأكد من وجود الملف داخل مجلد data."
            )
        with self.knowledge_base_path.open("r", encoding="utf-8") as file:
            self.knowledge_base: dict[str, Any] = json.load(file)

        self.conditions: list[dict[str, Any]] = self.knowledge_base.get("conditions", [])
        if not self.conditions:
            raise ValueError("قاعدة المعرفة لا تحتوي على حالات.")

        # قاموس الأعراض المعتمدة: المفتاح نص مطبّع والقيمة النص الأصلي.
        self._symptoms: dict[str, str] = {}
        for condition in self.conditions:
            for symptom in condition.get("symptoms", []):
                if isinstance(symptom, str) and symptom.strip():
                    self._symptoms.setdefault(normalize_arabic(symptom), symptom.strip())

    def get_symptoms(self) -> list[str]:
        """إرجاع قائمة الأعراض الفريدة لعرضها في الواجهة."""
        return sorted(self._symptoms.values(), key=normalize_arabic)

    def get_categories(self) -> list[str]:
        """إرجاع التصنيفات المتاحة في قاعدة المعرفة."""
        return sorted({str(c.get("category", "عام")) for c in self.conditions})

    def get_condition_count(self) -> int:
        return len(self.conditions)

    def _resolve_selected_symptoms(self, selected_symptoms: Iterable[str]) -> tuple[set[str], list[str]]:
        if isinstance(selected_symptoms, (str, bytes)):
            raise ValueError("مرّر الأعراض كقائمة، مثل ['كحة خفيفة', 'عطس']، وليس كنص واحد.")
        try:
            submitted = list(selected_symptoms)
        except TypeError as exc:
            raise ValueError("الأعراض يجب أن تكون قائمة.") from exc

        if len(submitted) > 40:
            raise ValueError("اختار 40 عرضًا أو أقل في كل تقييم.")

        normalized = {normalize_arabic(s) for s in submitted if isinstance(s, str) and s.strip()}
        if not normalized:
            raise ValueError("اختار عرضًا واحدًا على الأقل.")

        valid = normalized.intersection(self._symptoms.keys())
        unknown = [str(s) for s in submitted
                   if isinstance(s, str) and s.strip()
                   and normalize_arabic(s) not in self._symptoms]
        if not valid:
            raise ValueError("لم أتعرف على الأعراض. اختار الأعراض من القائمة التي يوفرها النظام.")
        return valid, unknown

    def evaluate(self, selected_symptoms: Iterable[str]) -> dict[str, Any]:
        """تشغيل الاستدلال وإرجاع الحالات المتوافقة وتفسير كل نتيجة.

        الترتيب مبني على عدد الأعراض المتطابقة فقط؛ لا يمثل نسبة احتمال
        أو دقة تشخيصية. الحالات لا تظهر إلا عند وجود تطابق واحد على الأقل.
        """
        selected, unknown = self._resolve_selected_symptoms(selected_symptoms)
        canonical_selected = [self._symptoms[s] for s in sorted(selected)]
        results: list[dict[str, Any]] = []

        for condition in self.conditions:
            condition_symptoms = condition.get("symptoms", [])
            normalized_condition = {
                normalize_arabic(s): s for s in condition_symptoms if isinstance(s, str)
            }
            matched_keys = selected.intersection(normalized_condition.keys())
            if not matched_keys:
                continue

            matched = [normalized_condition[k] for k in sorted(matched_keys)]
            remaining = [s for s in condition_symptoms
                         if normalize_arabic(s) not in selected]
            results.append({
                "id": condition.get("id", ""),
                "name": condition.get("name", "حالة غير مسماة"),
                "category": condition.get("category", "عام"),
                "matched_symptoms": matched,
                "matched_count": len(matched),
                "total_symptoms_in_knowledge_base_entry": len(condition_symptoms),
                "other_symptoms_listed_for_condition": remaining[:6],
                "supporting_clues": condition.get("supporting_clues", []),
                "rules": condition.get("rules", []),
                "red_flags": condition.get("red_flags", []),
                "note": condition.get("note", ""),
                "reason": "ظهرت هذه الحالة لأن بعض الأعراض المختارة موجودة أيضًا في مدخلها بقاعدة المعرفة.",
            })

        # فرز ثابت وواضح؛ عدد التطابقات ليس احتمالًا طبيًا.
        results.sort(key=lambda item: (-item["matched_count"], item["name"]))

        urgent_selected = [
            phrase for phrase in URGENT_PHRASES
            if any(normalize_arabic(phrase) in normalize_arabic(symptom)
                   or normalize_arabic(symptom) in normalize_arabic(phrase)
                   for symptom in canonical_selected)
        ]

        return {
            "selected_symptoms": canonical_selected,
            "results": results,
            "urgent_alert": bool(urgent_selected),
            "urgent_alert_items": urgent_selected,
            "unknown_symptoms_ignored": unknown,
            "result_message": (
                "تم العثور على حالات تشترك مع الأعراض المختارة في عرض واحد أو أكثر."
                if results else
                "لم توجد مطابقة مباشرة في قاعدة المعرفة. هذا لا يستبعد وجود مشكلة صحية."
            ),
            "safety_message": (
                "هذه النتائج تثقيفية وليست تشخيصًا طبيًا. قد تتشابه أعراض أمراض مختلفة، "
                "ولا يمثل عدد الأعراض المتطابقة احتمال الإصابة. استشر مختصًا صحيًا لتقييم الأعراض."
            ),
            "knowledge_base_version": self.knowledge_base.get("version", "غير محدد"),
        }


if __name__ == "__main__":
    # هذا الجزء فقط لتشغيل المحرك من الطرفية وفحصه؛ الواجهة تستدعي evaluate().
    engine = InferenceEngine()
    print("MediExpert - محرك الاستدلال")
    print(f"تم تحميل {engine.get_condition_count()} مدخلًا من قاعدة المعرفة.")
    print("الأعراض المتاحة:")
    for index, symptom in enumerate(engine.get_symptoms(), start=1):
        print(f"{index}. {symptom}")
    raw = input("\nاكتب أرقام الأعراض مفصولة بفواصل (مثال: 1,3): ").strip()
    try:
        indexes = [int(x.strip()) for x in raw.split(",") if x.strip()]
        symptoms = engine.get_symptoms()
        if not indexes or any(i < 1 or i > len(symptoms) for i in indexes):
            raise ValueError("اكتب أرقامًا صحيحة من القائمة.")
        result = engine.evaluate([symptoms[i - 1] for i in indexes])
        print("\n" + result["result_message"])
        for item in result["results"]:
            print(f"\n- {item['name']} ({item['category']})")
            print("  الأعراض المتطابقة: " + "، ".join(item["matched_symptoms"]))
            print("  السبب: " + item["reason"])
        print("\nتنبيه: " + result["safety_message"])
    except (ValueError, TypeError) as exc:
        print(f"خطأ: {exc}")
