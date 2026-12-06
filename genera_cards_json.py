import os
import re
import json
import urllib.parse

BASE_URL = "https://charisard48-commits.github.io/cubo"
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))

FOLDER_TO_TYPE = {
    "creature": "Creature",
    "instant": "Instant",
    "sorcery": "Sorcery",
    "enchantment": "Enchantment",
    "artefatti": "Artifact",
    "planeswalker": "Planeswalker",
    "terre": "Land",
    "battle": "Battle",
    "token": "Token"
}

VALID_EXTS = {".png", ".jpg", ".jpeg", ".webp"}

DFC_FRONT_HINTS = [
    "dung defender",
    "dugg defender",
    "false knight",
    "flowey",
    "troupe master grimm",
    "obamna",
    "schilvio",
    "soul master",
    "the knight",
    "trobbio, master of the stage",
    "undyne",
    "zote",
    "eevee",
    "lace",
    "hollow knight",
    "hoshimi miyabi",
    "miyabi",
    "kayn",
    "lan party"
]

def clean_card_name(filename: str) -> str:
    name = os.path.splitext(filename)[0]
    name = re.sub(r"\s*\(\d+\)\s*$", "", name)
    name = re.sub(r"_s\b", "'s", name)
    name = re.sub(r"_t\b", "'t", name)
    if "-" in name and name == name.lower():
        name = name.replace("-", " ").title()
    return name.strip()

def make_slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", text.lower()).strip("_")

def build_image_url(rel_path: str) -> str:
    parts = rel_path.replace("\\", "/").split("/")
    encoded = "/".join(urllib.parse.quote(p) for p in parts)
    return f"{BASE_URL}/{encoded}"

def get_unique_id(card_type: str, card_name: str, used_ids: set) -> str:
    base_id = f"{card_type.lower()}_{make_slug(card_name)}"
    card_id = base_id
    counter = 2
    while card_id in used_ids:
        card_id = f"{base_id}_{counter}"
        counter += 1
    used_ids.add(card_id)
    return card_id

def front_priority(filename: str, subfolder_name: str) -> tuple:
    clean = clean_card_name(filename).lower()
    folder = subfolder_name.lower().strip()

    # 0: Corrispondenza esatta col nome della sottocartella
    if clean == folder:
        rank = 0
    # 1: Corrisponde a una parola chiave nota del fronte (a parola intera)
    elif any(re.search(rf"\b{re.escape(h)}\b", clean) for h in DFC_FRONT_HINTS):
        rank = 1
    # 2: Inizia col nome della sottocartella
    elif folder and re.match(rf"^{re.escape(folder)}\b", clean):
        rank = 2
    # 3: Retro / evoluzione
    else:
        rank = 3

    return (rank, len(clean), clean)

def process_folder(current_dir: str, card_type: str, cards: dict, used_ids: set, logs: dict):
    for entry in sorted(os.listdir(current_dir)):
        full_path = os.path.join(current_dir, entry)

        if os.path.isfile(full_path):
            ext = os.path.splitext(entry)[1].lower()
            if ext not in VALID_EXTS:
                continue

            card_name = clean_card_name(entry)
            card_id = get_unique_id(card_type, card_name, used_ids)
            rel_path = os.path.relpath(full_path, ROOT_DIR)

            front_face = {
                "name": card_name,
                "type": card_type,
                "cost": 0,
                "image": build_image_url(rel_path)
            }

            if card_type == "Land":
                front_face["_mana"] = [":{Any}"]

            cards[card_id] = {
                "id": card_id,
                "face": {
                    "front": front_face
                },
                "name": card_name,
                "type": card_type,
                "cost": 0,
                "isToken": (card_type == "Token")
            }
            logs["single"] += 1

        elif os.path.isdir(full_path):
            sub_entries = sorted(os.listdir(full_path))
            sub_dirs = [d for d in sub_entries if os.path.isdir(os.path.join(full_path, d))]
            sub_images = [
                f for f in sub_entries
                if os.path.isfile(os.path.join(full_path, f))
                and os.path.splitext(f)[1].lower() in VALID_EXTS
            ]

            if len(sub_dirs) == 0 and len(sub_images) >= 2:
                sub_images.sort(key=lambda f: front_priority(f, entry))

                if len(sub_images) == 2:
                    front_file, back_file = sub_images[0], sub_images[1]
                    front_name = clean_card_name(front_file)
                    back_name = clean_card_name(back_file)
                    card_id = get_unique_id(card_type, front_name, used_ids)

                    front_rel = os.path.relpath(os.path.join(full_path, front_file), ROOT_DIR)
                    back_rel = os.path.relpath(os.path.join(full_path, back_file), ROOT_DIR)
                    back_type = "Creature" if card_type == "Battle" else card_type

                    cards[card_id] = {
                        "id": card_id,
                        "face": {
                            "front": {
                                "name": front_name,
                                "type": card_type,
                                "cost": 0,
                                "image": build_image_url(front_rel)
                            },
                            "back": {
                                "name": back_name,
                                "type": back_type,
                                "cost": 0,
                                "image": build_image_url(back_rel)
                            }
                        },
                        "name": f"{front_name} // {back_name}",
                        "type": card_type,
                        "cost": 0
                    }
                    logs["dfc"].append(f"{front_name} // {back_name}")

                else:
                    base_file = sub_images[0]
                    evo_files = sub_images[1:]

                    base_name = clean_card_name(base_file)
                    base_id = get_unique_id(card_type, base_name, used_ids)
                    base_rel = os.path.relpath(os.path.join(full_path, base_file), ROOT_DIR)

                    cards[base_id] = {
                        "id": base_id,
                        "face": {
                            "front": {
                                "name": base_name,
                                "type": card_type,
                                "cost": 0,
                                "image": build_image_url(base_rel)
                            }
                        },
                        "name": base_name,
                        "type": card_type,
                        "cost": 0,
                        "isToken": False
                    }

                    evo_names = []
                    for evo_file in evo_files:
                        evo_name = clean_card_name(evo_file)
                        evo_id = get_unique_id(card_type, evo_name, used_ids)
                        evo_rel = os.path.relpath(os.path.join(full_path, evo_file), ROOT_DIR)

                        cards[evo_id] = {
                            "id": evo_id,
                            "face": {
                                "front": {
                                    "name": evo_name,
                                    "type": card_type,
                                    "cost": 0,
                                    "image": build_image_url(evo_rel)
                                }
                            },
                            "name": evo_name,
                            "type": card_type,
                            "cost": 0,
                            "isToken": True
                        }
                        evo_names.append(evo_name)

                    logs["multi"].append(f"{base_name} -> {', '.join(evo_names)}")
            else:
                process_folder(full_path, card_type, cards, used_ids, logs)

def main():
    cards = {}
    used_ids = set()
    logs = {"single": 0, "dfc": [], "multi": []}

    for folder_name in sorted(os.listdir(ROOT_DIR)):
        full_folder = os.path.join(ROOT_DIR, folder_name)
        if not os.path.isdir(full_folder):
            continue

        card_type = FOLDER_TO_TYPE.get(folder_name.lower())
        if not card_type:
            continue

        process_folder(full_folder, card_type, cards, used_ids, logs)

    output_path = os.path.join(ROOT_DIR, "cards.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(cards, f, indent=2, ensure_ascii=False)

    print(f"\nCompletato! Totale voci generate in cards.json: {len(cards)}")
    print(f"- Carte singole: {logs['single']}")
    print(f"- Carte bifronte (Front // Back): {len(logs['dfc'])}")
    for pair in logs["dfc"]:
        print(f"    * {pair}")
    if logs["multi"]:
        print(f"- Carte multi-forma (Base + Forme/Token): {len(logs['multi'])}")
        for m in logs["multi"]:
            print(f"    * {m}")

if __name__ == "__main__":
    main()