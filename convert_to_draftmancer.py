import json
import re
from pathlib import Path

INPUT_FILE = "cards.json"
OUTPUT_FILE = "draftmancer_cube.txt"
EXCLUDE_BASIC_LANDS = True

BASIC_LANDS = {"Plains", "Island", "Swamp", "Mountain", "Forest", "Wastes"}
VALID_RARITIES = {"common", "uncommon", "rare", "mythic", "special"}


def format_mana_cost(raw_cost, card_type: str) -> str:
    if raw_cost is None or raw_cost == "":
        return ""
    if isinstance(raw_cost, (int, float)):
        val = int(raw_cost)
        if val == 0 and "Land" in card_type:
            return ""
        return f"{{{val}}}"
    cost_str = str(raw_cost).strip()
    if not cost_str:
        return ""
    if "{" in cost_str:
        return cost_str
    tokens = re.findall(r"\d+|[WUBRGCSXYZ]", cost_str.upper())
    return "".join(f"{{{t}}}" for t in tokens) if tokens else cost_str


def parse_type_line(raw_type: str):
    if not raw_type:
        return "Artifact", []
    parts = re.split(r"\s*[—–-]\s*", raw_type.strip(), maxsplit=1)
    main_type = parts[0].strip()
    subtypes = [s.strip() for s in parts[1].split() if s.strip()] if len(parts) > 1 else []
    return main_type, subtypes


def convert():
    raw_data = json.loads(Path(INPUT_FILE).read_text(encoding="utf-8"))

    if isinstance(raw_data, list):
        entries = raw_data
    elif isinstance(raw_data, dict):
        if "cards" in raw_data and isinstance(raw_data["cards"], list):
            entries = raw_data["cards"]
        else:
            entries = list(raw_data.values())
    else:
        raise ValueError("Formato di cards.json non riconosciuto.")

    custom_cards = []
    seen_names = set()
    skipped_tokens = 0
    skipped_invalid = 0

    for card in entries:
        if not isinstance(card, dict):
            continue

        if card.get("isToken", False):
            skipped_tokens += 1
            continue

        face = card.get("face") or {}
        front = face.get("front") or {}
        back = face.get("back") or {}

        name = (
            front.get("name")
            or card.get("name")
            or card.get("nome")
            or ""
        ).strip()

        image_url = (
            front.get("image")
            or front.get("image_uri")
            or front.get("img")
            or card.get("image")
            or ""
        ).strip()

        if not name or not image_url:
            skipped_invalid += 1
            continue

        if EXCLUDE_BASIC_LANDS and name in BASIC_LANDS:
            continue

        if name in seen_names:
            print(f"[Avviso] Carta duplicata ignorata: {name}")
            continue
        seen_names.add(name)

        raw_type = (
            front.get("type")
            or card.get("type")
            or card.get("tipo")
            or "Artifact"
        )
        main_type, subtypes = parse_type_line(raw_type)

        raw_cost = front.get("cost") if front.get("cost") is not None else card.get("cost")
        mana_cost = format_mana_cost(raw_cost, main_type)

        raw_rarity = str(card.get("rarity") or front.get("rarity") or "rare").strip().lower()
        rarity = raw_rarity if raw_rarity in VALID_RARITIES else "rare"

        dm_card = {
            "name": name,
            "rarity": rarity,
            "mana_cost": mana_cost,
            "type": main_type,
            "image_uris": {
                "en": image_url
            },
        }
        if subtypes:
            dm_card["subtypes"] = subtypes

        back_image = (
            back.get("image")
            or back.get("image_uri")
            or back.get("img")
            or ""
        ).strip()
        if back_image:
            back_type, back_subtypes = parse_type_line(back.get("type") or raw_type)
            back_obj = {
                "name": (back.get("name") or f"{name} (Back)").strip(),
                "type": back_type,
                "image_uris": {
                    "en": back_image
                },
            }
            if back_subtypes:
                back_obj["subtypes"] = back_subtypes
            dm_card["back"] = back_obj

        custom_cards.append(dm_card)

    output_lines = [
        "[CustomCards]",
        json.dumps(custom_cards, indent=2, ensure_ascii=False),
        "[MainSlot]",
    ]
    for c in custom_cards:
        output_lines.append(f"1 {c['name']}")

    Path(OUTPUT_FILE).write_text("\n".join(output_lines) + "\n", encoding="utf-8")

    print(f"Completato: {len(custom_cards)} carte esportate in '{OUTPUT_FILE}'.")
    if skipped_tokens:
        print(f"- {skipped_tokens} token / forme secondarie esclusi.")
    if skipped_invalid:
        print(f"- {skipped_invalid} voci saltate (nome o URL immagine mancante).")


if __name__ == "__main__":
    convert()
