import json
import shutil
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sound_downloader import download


MP3 = b"\xff\xfb" + bytes(200)


def row(number, forms):
    return {
        "id": number,
        "sukirciuota_b": forms,
        "failas": f"{download.AUDIO_BASE}{number}.mp3",
    }


def response(data):
    stream = BytesIO(data)
    stream.headers = {"Content-Length": str(len(data))}
    return stream


def verb(infinitive, present, past, name=None):
    return {
        "id": name or infinitive,
        "word": infinitive,
        "partOfSpeech": "verb",
        "forms": {"infinitive": infinitive, "present3": present, "past3": past},
    }


class DownloadTests(unittest.TestCase):
    def setUp(self):
        # Inherit workspace permissions for isolated test data on Windows.
        self.root = Path(__file__).resolve().parent / f".download-{uuid4().hex}"
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)
        self.path = self.root / "data/words.json"
        self.path.parent.mkdir()
        # Keep the fixtures independent of recordings installed in the real dictionary.
        cards = [
            {"id": word, "word": word, "partOfSpeech": "noun"}
            for word in ("namas", "vanduo", "duona", "stotis")
        ]
        cards.extend([
            verb("stotis", "stojasi", "stojosi", "stotis_verb"),
            verb("gesti", "genda", "gedo"),
            verb("pakasti", "pakasa", "pakasė"),
            verb("ruošti", "ruošia", "ruošė"),
            {
                "id": "geras",
                "word": "geras",
                "partOfSpeech": "adjective",
                "forms": {"masculine": "geras", "feminine": "gera"},
            },
            {
                "id": "norėčiau",
                "word": "Norėčiau…",
                "partOfSpeech": "verb",
                "forms": {"infinitive": "norėti", "conditional1": "norėčiau"},
            },
        ])
        self.source = (json.dumps(cards, ensure_ascii=False, indent=2) + "\n").encode()
        self.path.write_bytes(self.source)
        self.report = self.root / "sound_downloader/report.json"
        network = patch.object(download, "urlopen")
        self.request = network.start()
        self.addCleanup(network.stop)

    def serve(self, rows, *responses):
        table = response(json.dumps({"data": rows}).encode())
        self.request.side_effect = [table, *responses]

    def test_one_table_and_exact_forms(self):
        rows = [
            row(1, "stotis"),
            row(2, "stotis, stojasi, stojosi"),
            row(3, "gesti, gęsta, geso"),
            row(4, "geras, gera"),
            row(5, "namas"),
            row(6, "namas"),
            row(7, "norėti, nori, norėjo"),
        ]
        self.serve(rows, response(MP3), response(MP3), response(MP3))
        ids = ["stotis", "stotis_verb", "gesti", "geras", "namas", "norėčiau", "pakasti"]
        report = download.run(self.root, ids)
        self.assertEqual(self.request.call_count, 4)
        self.assertEqual(self.request.call_args_list[0].args[0].data, b"action=vocabulary_list")
        self.assertEqual(
            {item["id"]: item["vdu_id"] for item in report["matched"]},
            {"stotis": 1, "stotis_verb": 2, "geras": 4},
        )
        self.assertCountEqual(report["not_found"], ["norėčiau", "pakasti"])
        self.assertCountEqual([item["id"] for item in report["ambiguous"]], ["gesti", "namas"])
        self.assertEqual(json.loads(self.report.read_bytes())["errors"], [])
        updated = self.path.read_bytes()
        paths = {
            "stotis": "/data/sound/s/stotis.mp3",
            "stotis_verb": "/data/sound/s/stotisverb.mp3",
            "geras": "/data/sound/g/geras.mp3",
        }
        for url in paths.values():
            self.assertEqual((self.root / url[1:]).read_bytes(), MP3)
            self.assertIn(f'"audio": "{url}"'.encode(), updated)
        cards = json.loads(updated)
        for card in cards:
            if card["id"] in report["downloaded"]:
                self.assertEqual(card.pop("audio"), paths[card["id"]])
        self.assertEqual(cards, json.loads(self.source))
        download.run(self.root, report["downloaded"])
        self.assertEqual(self.request.call_count, 4)
        self.assertEqual(self.path.read_bytes(), updated)

    def test_bad_recordings_do_not_block_later_cards(self):
        self.serve(
            [row(1, "namas"), row(2, "vanduo"), row(3, "duona")],
            response(b"<html>" * 100),
            TimeoutError(),
            response(MP3),
        )
        report = download.run(self.root, ["namas", "vanduo", "duona"])
        self.assertEqual([item["id"] for item in report["errors"]], ["namas", "vanduo"])
        self.assertEqual(report["downloaded"], ["duona"])
        self.assertEqual(list((self.root / "data/sound").rglob("*.mp3")), [
            self.root / "data/sound/d/duona.mp3",
        ])
        self.assertEqual(
            self.path.read_bytes().replace(b',\n    "audio": "/data/sound/d/duona.mp3"', b""),
            self.source,
        )

    def test_preview_and_unknown_ids(self):
        self.serve([row(1, "ruos\u030cti, ruošia, ruošė")])
        report = download.run(self.root, ["ruošti"], dry_run=True)
        self.assertEqual(report["matched"][0]["id"], "ruošti")
        self.assertEqual(report["downloaded"], [])
        self.assertTrue(self.report.is_file())
        self.assertFalse((self.root / "data/sound").exists())
        with self.assertRaises(ValueError):
            download.run(self.root, ["unknown"])
        self.assertEqual(self.request.call_count, 1)
        self.assertEqual(self.path.read_bytes(), self.source)

    def test_paired_noun_matches_both_nominatives_in_order(self):
        card = {
            "id": "senelis",
            "word": "senelis",
            "partOfSpeech": "noun",
            "forms": {
                "m": {"nominative": "senelis", "genitive": "senelio"},
                "f": {"nominative": "senelė", "genitive": "senelės"},
            },
        }
        self.path.write_bytes(json.dumps([card]).encode())
        self.serve([row(1, "senelis"), row(2, "senelis, senelė")], response(MP3))
        report = download.run(self.root)
        self.assertEqual(report["matched"][0]["vdu_id"], 2)
        self.assertEqual(report["downloaded"], ["senelis"])

    def test_existing_paths_and_empty_fields(self):
        source = (
            b'[{"id":"a","word":"a","partOfSpeech":"noun","audio":null},'
            b'{"id":"b","word":"b","partOfSpeech":"noun","audio":"/data/sound/b/b.mp3"},'
            b'{"id":"c","audio":"/custom/c.mp3"}]'
        )
        self.path.write_bytes(source)
        self.serve([row(1, "a"), row(2, "b")], response(MP3), response(MP3))
        report = download.run(self.root)
        self.assertEqual(report["downloaded"], ["a", "b"])
        self.assertEqual(self.path.read_bytes(), source.replace(b"null", b'"/data/sound/a/a.mp3"'))

    def test_existing_unlinked_file_is_preserved(self):
        target = self.root / "data/sound/n/namas.mp3"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"existing")
        self.serve([row(1, "namas")])
        report = download.run(self.root, ["namas"])
        self.assertEqual(report["errors"][0]["id"], "namas")
        self.assertEqual(target.read_bytes(), b"existing")
        self.assertEqual(self.path.read_bytes(), self.source)

    def test_latin_paths_are_unique_across_separate_runs(self):
        cards = [
            {"id": "test_šuo", "word": "Šuo", "partOfSpeech": "noun"},
            verb("kasti", "kasa", "kasė"),
            verb("kąsti", "kanda", "kando"),
        ]
        self.path.write_bytes(json.dumps(cards).encode())
        self.serve([row(1, "kąsti, kanda, kando")], response(MP3))
        download.run(self.root, ["kąsti"])
        self.serve([row(2, "šuo"), row(3, "kasti, kasa, kasė")], response(MP3), response(MP3))
        download.run(self.root)
        updated = json.loads(self.path.read_bytes())
        self.assertEqual([card.pop("audio") for card in updated], [
            "/data/sound/s/testsuo.mp3",
            "/data/sound/k/kasti.mp3",
            "/data/sound/k/kastix.mp3",
        ])
        self.assertEqual(updated, cards)
