"""Fetch the single VDU learner dictionary entry for namas and its recording."""

import json
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
PAGE = "https://kalbu.vdu.lt/mokymosi-priemones/tartis/"
TAB = PAGE + "#tarties-zodynas-negimtakalbiams"
TABLE = "https://kalbu.vdu.lt/wp-admin/admin-ajax.php"
AUDIO_BASE = "https://kalbu.vdu.lt/wp-content/themes/kalbu/assets/priemone6/negimtakalbiams/"


def find_namas(rows):
    matches = [row for row in rows if row["sukirciuota_b"] == "namas"]
    if len(matches) != 1:
        raise ValueError(f"Ожидалась одна запись namas, найдено {len(matches)}.")
    entry = matches[0]
    url = entry.get("failas") or ""
    if not url.startswith(AUDIO_BASE) or not url.endswith(".mp3"):
        raise ValueError("Словарь не вернул ожидаемую ссылку на MP3.")
    return entry


def fetch():
    # The learner tab loads one table and filters it locally.
    request = Request(
        TABLE,
        b"action=vocabulary_list",
        headers={"Referer": PAGE, "X-Requested-With": "XMLHttpRequest"},
    )
    with urlopen(request, timeout=30) as response:
        entry = find_namas(json.load(response)["data"])

    with urlopen(Request(entry["failas"], headers={"Referer": PAGE}), timeout=30) as response:
        audio = response.read()
    # Reject HTML error pages returned with a successful HTTP status.
    has_frame = audio[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xe3")
    if len(audio) < 128 or not (audio.startswith(b"ID3") or has_frame):
        raise ValueError("Вместо MP3 получены данные другого формата.")
    return entry, audio


if __name__ == "__main__":
    try:
        entry, audio = fetch()
        metadata = json.dumps({"source": TAB, **entry}, ensure_ascii=False, indent=2)
        (ROOT / "namas.mp3").write_bytes(audio)
        (ROOT / "namas.json").write_bytes((metadata + "\n").encode("utf-8"))
        print(f"VDU #{entry['id']} — namas.json, namas.mp3 ({len(audio)} байт)")
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Ошибка загрузки namas — {error}") from error
