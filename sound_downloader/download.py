"""Attach matching VDU learner dictionary recordings to local vocabulary cards."""

import argparse
import json
import re
import sys
from collections import defaultdict
from http.client import HTTPException
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import normalize
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
PAGE = "https://kalbu.vdu.lt/mokymosi-priemones/tartis/"
TABLE = "https://kalbu.vdu.lt/wp-admin/admin-ajax.php"
AUDIO_BASE = "https://kalbu.vdu.lt/wp-content/themes/kalbu/assets/priemone6/negimtakalbiams/"
MAX_AUDIO = 25 * 1024 * 1024


def fetch_table():
    request = Request(
        TABLE,
        b"action=vocabulary_list",
        headers={"Referer": PAGE, "X-Requested-With": "XMLHttpRequest"},
    )
    with urlopen(request, timeout=30) as response:
        rows = json.load(response).get("data")
    if not isinstance(rows, list) or not rows:
        raise ValueError("VDU не вернул таблицу словаря.")
    return rows


def fetch_mp3(url):
    if not url.startswith(AUDIO_BASE) or not url.lower().endswith(".mp3"):
        raise ValueError("Неожиданный адрес MP3 в словаре VDU.")
    with urlopen(Request(url, headers={"Referer": PAGE}), timeout=30) as response:
        data = response.read(MAX_AUDIO + 1)
        if response.headers.get("Content-Length") and len(data) != int(response.headers["Content-Length"]):
            raise ValueError("Загрузка MP3 не завершена.")
    # The server can return an HTML error page with a successful HTTP status.
    if not 128 <= len(data) <= MAX_AUDIO or not data.startswith(
        (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa", b"\xff\xe3", b"\xff\xe2")
    ):
        raise ValueError("Некорректный MP3 или размер файла.")
    return data


def key(text):
    return normalize("NFC", " ".join(text.split()).casefold())


def latin_letters(text):
    return re.sub("[^a-z]", "", normalize("NFD", text.casefold()))


def audio_paths(cards):
    # Reserve existing paths before resolving collisions such as kasti and kąsti.
    used = {card["audio"] for card in cards if card.get("audio")}
    paths = {}
    for card in cards:
        name = card["id"]
        if card.get("audio"):
            paths[name] = card["audio"]
            continue
        initial = latin_letters(card["word"])[:1]
        stem = latin_letters(name)
        if not initial or not stem:
            raise ValueError(f"Недопустимое имя для аудиофайла: {name}")
        while f"/data/sound/{initial}/{stem}.mp3" in used:
            stem += "x"
        paths[name] = f"/data/sound/{initial}/{stem}.mp3"
        used.add(paths[name])
    return paths


def card_forms(card):
    forms = card.get("forms", {})
    if card["id"] == "norėčiau":
        return (key(forms["conditional1"]),)
    if card["partOfSpeech"] == "verb":
        return tuple(key(forms[name]) for name in ("infinitive", "present3", "past3"))
    if card["partOfSpeech"] == "noun" and "m" in forms and "f" in forms:
        return key(forms["m"]["nominative"]), key(forms["f"]["nominative"])
    if forms.get("masculine") and forms.get("feminine"):
        return key(forms["masculine"]), key(forms["feminine"])
    return (key(card["word"]),)


def index_table(rows):
    by_word = defaultdict(list)
    for row in rows:
        if row.get("failas"):
            forms = tuple(key(part) for part in row["sukirciuota_b"].split(","))
            by_word[forms[0]].append((forms, row))
    return by_word


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(temp.name)
    try:
        with temp:
            temp.write(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def update_dictionary(path, source, cards, paths):
    # Preserve the original spacing of entries with nonstandard indentation.
    decoder = json.JSONDecoder()
    chunks = []
    offset = 0
    for card in cards:
        start = source.index("{", offset)
        _, end = decoder.raw_decode(source, start)
        raw = source[start:end]
        if card["id"] in paths:
            audio = json.dumps(paths[card["id"]], ensure_ascii=False)
            if "audio" in card:
                raw = re.sub(r'("audio"\s*:\s*)(null|"")', lambda m: m[1] + audio, raw)
            else:
                gap = raw[1:raw.index('"')]
                last = len(raw[:-1].rstrip())
                raw = raw[:last] + "," + gap + '"audio": ' + audio + raw[last:]
            card["audio"] = paths[card["id"]]
        chunks.extend((source[offset:start], raw))
        offset = end
    chunks.append(source[offset:])
    updated = "".join(chunks)
    if json.loads(updated) != cards:
        raise ValueError("Не удалось безопасно обновить поля audio.")
    if path.read_bytes() != source.encode("utf-8"):
        raise ValueError("Словарь изменился во время загрузки. Проверьте скачанные файлы.")
    write_atomic(path, updated.encode("utf-8"))


def run(root, ids=(), dry_run=False):
    dictionary = root / "data" / "words.json"
    source = dictionary.read_bytes().decode("utf-8")
    cards = json.loads(source)
    known = {card["id"] for card in cards}
    if len(known) != len(cards):
        raise ValueError("В словаре повторяются id.")
    unknown = set(ids) - known
    if unknown:
        raise ValueError("Неизвестные id: " + ", ".join(sorted(unknown)))

    urls = audio_paths(cards)
    pending = []
    for card in cards:
        name = card["id"]
        if ids and name not in ids:
            continue
        if not re.fullmatch(r"[\w …-]+", name):
            raise ValueError(f"Недопустимый id для имени файла: {name}")
        audio = card.get("audio")
        if audio and (
            not re.fullmatch(r"/data/sound/[a-z]/[a-z]+\.mp3", audio)
            or (root / audio[1:]).is_file()
        ):
            continue
        pending.append(card)

    report = {"matched": [], "downloaded": [], "not_found": [], "ambiguous": [], "errors": []}
    index = index_table(fetch_table()) if pending else {}
    paths = {}
    try:
        for card in pending:
            name = card["id"]
            try:
                expected = card_forms(card)
            except KeyError as error:
                report["errors"].append({"id": name, "error": f"Отсутствует форма {error}."})
                continue
            candidates = index.get(expected[0], [])
            matches = [row for forms, row in candidates if forms == expected]
            if not candidates:
                report["not_found"].append(name)
                continue
            # A shared infinitive alone cannot distinguish gesti, genda from gesti, gęsta.
            if len(matches) != 1:
                report["ambiguous"].append({
                    "id": name,
                    "expected": expected,
                    "candidates": [
                        {"vdu_id": row["id"], "forms": row["sukirciuota_b"]}
                        for _, row in candidates
                    ],
                })
                continue

            row = matches[0]
            report["matched"].append({"id": name, "vdu_id": row["id"], "url": row["failas"]})
            if dry_run:
                continue
            target = root / urls[name][1:]
            try:
                if target.exists():
                    raise FileExistsError("Файл уже существует без привязки к карточке.")
                write_atomic(target, fetch_mp3(row["failas"]))
            except (OSError, HTTPException, ValueError) as error:
                report["errors"].append({"id": name, "error": str(error)})
                continue
            if not card.get("audio"):
                paths[name] = urls[name]
            report["downloaded"].append(name)
    finally:
        # Keep completed downloads linked even if a long run is interrupted.
        if paths:
            update_dictionary(dictionary, source, cards, paths)
        write_atomic(
            root / "sound_downloader" / "report.json",
            (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
    return report


def main():
    # Redirected output on Windows can default to a code page without Cyrillic.
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    if not sys.stderr.isatty():
        sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Загрузка записей из учебного словаря VDU.")
    parser.add_argument("ids", nargs="*", help="ID карточек. По умолчанию все без аудио.")
    parser.add_argument("--dry-run", action="store_true", help="Только сопоставление и отчёт.")
    args = parser.parse_args()
    try:
        report = run(ROOT, args.ids, args.dry_run)
    except (OSError, HTTPException, ValueError, KeyError) as error:
        sys.exit(f"Ошибка: {error}")
    print(
        f"Совпадений: {len(report['matched'])}, скачано: {len(report['downloaded'])}, "
        f"не найдено: {len(report['not_found'])}, неоднозначно: {len(report['ambiguous'])}, "
        f"ошибок: {len(report['errors'])}. Отчёт: sound_downloader/report.json"
    )
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
