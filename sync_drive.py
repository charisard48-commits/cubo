import os
import json
import time
import shutil
import urllib.parse
import urllib.request
import urllib.error

DRIVE_FOLDER_ID = "1KvjTh9zDTbsNcmuZndbv0PBQsMRkLM3H"
API_KEY = os.environ["GDRIVE_API_KEY"]
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
MANIFEST_PATH = os.path.join(ROOT_DIR, ".drive_manifest.json")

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

    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as resp, open(dest_path, "wb") as out:
                shutil.copyfileobj(resp, out)
            time.sleep(0.35)
            return "ok"
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="ignore")
            if e.code == 403 and any(k in err_body for k in ("cannotDownloadFile", "fileNotDownloadable")):
                print(f"[SALTATO - Download bloccato dal proprietario] {os.path.basename(dest_path)}")
                return "skip"
            if e.code in (403, 429, 500, 502, 503, 504) and attempt < 4:
                wait = 5 * (2 ** attempt)
                print(f"[ATTESA {wait}s] HTTP {e.code} su {os.path.basename(dest_path)}: {err_body[:160]}")
                time.sleep(wait)
            else:
                print(f"[ERRORE] HTTP {e.code} su {os.path.basename(dest_path)}: {err_body[:250]}")
                raise
    return "fail"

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

    try:
        # 1. Scarica file nuovi o modificati
        for rel_path, info in sorted(remote_files.items()):
            local_path = os.path.join(ROOT_DIR, *rel_path.split("/"))
            if not os.path.exists(local_path) or old_manifest.get(rel_path) != info["md5"]:
                print(f"[SCARICO] {rel_path}")
                status = download_file(info["id"], local_path)
                if status == "ok":
                    new_manifest[rel_path] = info["md5"]
                    downloaded += 1
                elif status == "skip":
                    skipped += 1

        # 2. Rimuove file eliminati da Google Drive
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

    print(f"Sincronizzazione completata: {downloaded} scaricati, {deleted} eliminati, {skipped} saltati.")

if __name__ == "__main__":
    main()
