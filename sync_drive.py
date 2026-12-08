import os
import json
import time
import shutil
import urllib.parse
import urllib.request
import urllib.error

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))

# Carica eventuali variabili da un file .env locale (ignorato da Git)
env_path = os.path.join(ROOT_DIR, ".env")
if os.path.exists(env_path):
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))

DRIVE_FOLDER_ID = os.environ["DRIVE_FOLDER_ID"]
API_KEY = os.environ["GDRIVE_API_KEY"]
MANIFEST_PATH = os.path.join(ROOT_DIR, ".drive_manifest.json")
MAX_DOWNLOADS_PER_RUN = 120

ALLOWED_ROOT_FOLDERS = {
    "creature",
    "instant",
    "sorcery",
    "enchantment",
    "artefatti",
    "planeswalker",
    "terre",
    "battle",
    "token"
}

VALID_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
FOLDER_MIME = "application/vnd.google-apps.folder"

def drive_list_children(folder_id: str) -> list:
    items = []
    page_token = None

    while True:
        params = {
            "q": f"'{folder_id}' in parents and trashed = false",
            "fields": "nextPageToken, files(id, name, mimeType, md5Checksum)",
            "pageSize": "1000",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
            "key": API_KEY
        }
        if page_token:
            params["pageToken"] = page_token

        url = "https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        items.extend(data.get("files", []))
        page_token = data.get("nextPageToken")
        if not page_token:
            break

    return items

def scan_drive_folder(folder_id: str, rel_prefix: str, remote_files: dict, is_root: bool = False):
    for item in drive_list_children(folder_id):
        safe_name = item["name"].replace("/", "_").replace("\\", "_")
        mime = item.get("mimeType", "")

        if is_root and safe_name.lower() not in ALLOWED_ROOT_FOLDERS:
            continue

        rel_path = f"{rel_prefix}/{safe_name}" if rel_prefix else safe_name

        if mime == FOLDER_MIME:
            scan_drive_folder(item["id"], rel_path, remote_files, is_root=False)
        else:
            ext = os.path.splitext(safe_name)[1].lower()
            if ext in VALID_EXTS:
                remote_files[rel_path] = {
                    "id": item["id"],
                    "md5": item.get("md5Checksum", "")
                }

def download_file(file_id: str, dest_path: str) -> str:
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    url = f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media&key={API_KEY}"

    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp, open(dest_path, "wb") as out:
                shutil.copyfileobj(resp, out)
            time.sleep(0.4)
            return "ok"
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            if e.code == 403 and any(k in err_body for k in ("cannotDownloadFile", "fileNotDownloadable")):
                print(f"[SALTATO - Protetto] {os.path.basename(dest_path)}")
                return "skip"
            if e.code == 403 and "<html" in err_body.lower():
                print(f"[PAUSA BLOCCO GOOGLE] Raggiunto limite IP su {os.path.basename(dest_path)}. Salvo i progressi finora.")
                return "rate_limit"
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(5 * (attempt + 1))
            else:
                print(f"[SALTATO - HTTP {e.code}] {os.path.basename(dest_path)}")
                return "skip"
    return "skip"

def main():
    old_manifest = {}
    if os.path.exists(MANIFEST_PATH):
        with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
            old_manifest = json.load(f)

    remote_files = {}
    scan_drive_folder(DRIVE_FOLDER_ID, "", remote_files, is_root=True)

    new_manifest = dict(old_manifest)
    downloaded = 0
    deleted = 0
    skipped = 0
    has_more = False

    to_download = [
        (rel_path, info)
        for rel_path, info in sorted(remote_files.items())
        if not os.path.exists(os.path.join(ROOT_DIR, *rel_path.split("/")))
        or old_manifest.get(rel_path) != info["md5"]
    ]

    try:
        for idx, (rel_path, info) in enumerate(to_download):
            if downloaded >= MAX_DOWNLOADS_PER_RUN:
                print(f"[BLOCCO COMPLETATO] Scaricate {downloaded} carte. Rimangono {len(to_download) - idx} carte per il prossimo passaggio.")
                has_more = True
                break

            local_path = os.path.join(ROOT_DIR, *rel_path.split("/"))
            print(f"[SCARICO] {rel_path}")
            status = download_file(info["id"], local_path)

            if status == "ok":
                new_manifest[rel_path] = info["md5"]
                downloaded += 1
            elif status == "skip":
                skipped += 1
            elif status == "rate_limit":
                has_more = True
                break

        # Rimuove eventuali file cancellati da Drive
        for folder_name in os.listdir(ROOT_DIR):
            full_folder = os.path.join(ROOT_DIR, folder_name)
            if not os.path.isdir(full_folder) or folder_name.lower() not in ALLOWED_ROOT_FOLDERS:
                continue

            for dirpath, _, filenames in os.walk(full_folder, topdown=False):
                for fname in filenames:
                    full_file = os.path.join(dirpath, fname)
                    rel_path = os.path.relpath(full_file, ROOT_DIR).replace("\\", "/")
                    if rel_path not in remote_files:
                        print(f"[ELIMINO] {rel_path}")
                        os.remove(full_file)
                        new_manifest.pop(rel_path, None)
                        deleted += 1

                if dirpath != full_folder and not os.listdir(dirpath):
                    os.rmdir(dirpath)
    finally:
        with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
            json.dump(dict(sorted(new_manifest.items())), f, indent=2, ensure_ascii=False)

    github_output = os.environ.get("GITHUB_OUTPUT")
    if github_output:
        continue_next = "true" if (has_more and downloaded > 0) else "false"
        with open(github_output, "a", encoding="utf-8") as gh_out:
            gh_out.write(f"has_more={continue_next}\n")

    print(f"Riepilogo sessione: {downloaded} scaricati, {deleted} eliminati, {skipped} saltati.")

if __name__ == "__main__":
    main()
