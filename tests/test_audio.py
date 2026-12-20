"""タイ語会話の入力制約、音声の長さと形式、MCP応答と再生カードの整合性を検査する。

実モデルの代わりに長さの決まった波形を使い、MCPのツールとリソースをメモリ上で呼び出す。
ここで扱うのはサーバーが返すデータまで。ブラウザーでのデコードと再生操作は tests/player.cjs で扱う。
"""

import asyncio
import base64
import hashlib
import io
import json
import sys
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import ValidationError

from thai_dialogue_mcp.audio import DialogueRequest, RenderedAudio, Turn, render_dialogue
from thai_dialogue_mcp.server import create_server


def turns():
    """AとBがタイ語で1回ずつ発話する、最小の有効な会話を返す。"""
    return [Turn(speaker="A", text="สวัสดีค่ะ"), Turn(speaker="B", text="สวัสดีครับ")]


class FakeEngine:
    """1発話につき指定秒数の16 kHzの波形を返し、発話間の無音の挿入とWAV化は実際の処理に任せる。"""
    sample_rate = 16000

    def __init__(self, seconds):
        self.seconds = seconds

    def synthesize(self, text, voice):
        return np.full(round(self.seconds * self.sample_rate), 0.1, dtype=np.float32)

    def render(self, request):
        return render_dialogue(request, self)


def test_wav_timing_includes_only_inter_turn_pauses():
    """6秒の発話2回の間だけに0.25秒の無音が入り、合計12.25秒になること。

    WAVはモノラル・16ビット・16 kHzとし、フレーム数から計算した長さと応答の秒数が一致する。
    2人目は6.25秒で話し始め、最後の発話の終了時刻は音声全体の長さに一致する。
    """
    rendered = render_dialogue(DialogueRequest(turns=turns()), FakeEngine(6))
    with wave.open(io.BytesIO(rendered.wav)) as wav:
        assert wav.getnchannels() == 1
        assert wav.getsampwidth() == 2
        assert wav.getframerate() == 16000
        assert wav.getnframes() / wav.getframerate() == 12.25
    assert rendered.duration_seconds == 12.25
    assert rendered.timeline[1]["start_seconds"] == 6.25
    assert rendered.timeline[-1]["end_seconds"] == rendered.duration_seconds


@pytest.mark.parametrize("text", ["hello", "", "สวัสดี<script>", "กาแฟ 123"])
def test_reject_unsupported_text(text):
    """英語のみ、空文字、タグを含むタイ語、算用数字を含むタイ語を発話に指定すると入力エラーになること。"""
    with pytest.raises(ValidationError):
        Turn(speaker="A", text=text)


def test_reject_non_alternating_speakers():
    """話者Aが2回続く会話は、話者の交代を求める入力エラーになること。"""
    with pytest.raises(ValidationError, match="Alternate"):
        DialogueRequest(turns=[turns()[0], turns()[0]])


@pytest.mark.parametrize("seconds,ok", [(4, False), (6, True), (16, False)])
def test_mcp_roundtrip_duration_audio_and_output(tmp_path, seconds, ok):
    """2発話と無音の合計が10〜30秒のときだけMCPが音声を返すこと。

    1発話が6秒なら12.25秒のWAVを返し、音声や台本のファイルは保存しない。
    4秒なら8.25秒、16秒なら32.25秒になるため、長さのエラーと台本の調整比率を返す。
    目標秒数に上限を超える31秒を指定した場合もエラーになる。
    """
    async def run():
        server = create_server(renderer=FakeEngine(seconds), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            # このテストの既定サーバーは、方式一覧と合成の2ツールを公開し、3方式を所定の順で返す。
            tools = await client.list_tools()
            assert {t.name for t in tools.tools} == {
                "list_tts_providers",
                "synthesize_thai_dialogue",
            }
            options = await client.call_tool("list_tts_providers", {})
            catalog = json.loads(options.content[0].text)
            assert [p["provider"] for p in catalog["providers"]] == ["wayu", "vachana", "gemini"]
            result = await client.call_tool(
                "synthesize_thai_dialogue",
                {
                    "turns": [t.model_dump() for t in turns()],
                    "target_seconds": 20,
                },
            )
            assert result.isError == (not ok)
            metadata = json.loads(result.content[0].text)
            if ok:
                assert metadata["audio_delivery"] == "meta"
                assert len(result.content) == 1
                wav = base64.b64decode("".join(result.meta["audioBase64Parts"]), validate=True)
                with wave.open(io.BytesIO(wav)) as stream:
                    assert stream.getnframes() / stream.getframerate() == metadata["duration_seconds"]
                assert metadata["saved"] is False
                assert metadata["playback"] == "unconfirmed"
                assert "audio_path" not in metadata and "turns" not in metadata
                assert not list(tmp_path.iterdir())
                assert metadata["voice_count"] == 2
                assert metadata["provider"] == "wayu"
                assert 10 <= metadata["duration_seconds"] <= 30
            else:
                assert metadata["error"] == "duration_out_of_range"
                # 短すぎる場合だけ比率が1を超え、台本を長くする方向の提案になる。
                assert (metadata["suggested_text_ratio"] > 1) == (seconds < 5)
                assert not list(tmp_path.iterdir())
            invalid = await client.call_tool(
                "synthesize_thai_dialogue",
                {
                    "turns": [t.model_dump() for t in turns()],
                    "target_seconds": 31,
                },
            )
            assert invalid.isError

    asyncio.run(run())


@pytest.mark.parametrize(
    "provider,voices",
    [
        ("wayu", ["f_young_clear", "m_young_clear"]),
        ("vachana", ["th_f_1", "th_m_1"]),
        ("gemini", ["Fola", "Charon"]),
    ],
)
def test_speaker_voice_routing(provider, voices):
    """各方式の既定の声をA、Bの順で合成に渡し、同じ順序で発話記録にも残すこと。"""
    class RecordingEngine(FakeEngine):
        def __init__(self, seconds):
            super().__init__(seconds)
            self.seen = []

        def synthesize(self, text, voice):
            self.seen.append(voice)
            return super().synthesize(text, voice)

    engine = RecordingEngine(6)
    result = render_dialogue(DialogueRequest(turns=turns(), provider=provider), engine)
    assert engine.seen == voices
    assert [t["voice"] for t in result.timeline] == voices


def test_unknown_provider_and_voice_rejected():
    """未登録の音声方式と、Vachanaに存在しない声の指定をそれぞれ入力エラーにすること。"""
    with pytest.raises(ValidationError):
        DialogueRequest(turns=turns(), provider="unknown")
    with pytest.raises(ValidationError, match="Unknown vachana voice"):
        DialogueRequest(turns=turns(), provider="vachana", voice_a="unknown_voice")


def test_explicit_voice_overrides():
    """VachanaでAとBの声を明示すると、各話者に指定した声が選ばれること。"""
    request = DialogueRequest(turns=turns(), provider="vachana", voice_a="th_f_2", voice_b="th_m_2")
    assert request.voices == {"A": "th_f_2", "B": "th_m_2"}


@pytest.mark.parametrize("delivery", ["meta", "audio_content"])
def test_player_resource_and_private_listening_result(tmp_path, delivery):
    """再生カードの参照先が一致し、指定した経路だけに音声を渡し、聞き取りの台本と訳を伏せること。

    合成ツールの2つのURIと方式一覧のplayer_uriが、実際に取得できる同じカードを指す。
    v1〜v1.5の固定URIでも現在のHTMLが返る。既定のmetaでは分割したBase64を、
    audio_contentではWAVを1件だけ返す。どちらの経路でも応答のバイト数とハッシュは
    復元したWAVに一致し、保存を指定しない限り出力ディレクトリは作られない。
    """
    async def run():
        dest = tmp_path / "missing"
        server = create_server(renderer=FakeEngine(6), output_dir=dest)
        async with create_connected_server_and_client_session(server) as client:
            tool = next(
                t for t in (await client.list_tools()).tools if t.name == "synthesize_thai_dialogue"
            )
            uri = tool.meta["ui"]["resourceUri"]
            delivery_field = tool.inputSchema["properties"]["audio_delivery"]
            assert delivery_field["default"] == "meta"
            assert set(delivery_field["enum"]) == {"meta", "audio_content"}
            # MCP Apps、ChatGPT、診断用の方式一覧のいずれから参照しても、同じURIであること。
            assert uri == tool.meta["openai/outputTemplate"]
            options = await client.call_tool("list_tts_providers", {})
            assert json.loads(options.content[0].text)["player_uri"] == uri
            resource = next(r for r in (await client.list_resources()).resources if str(r.uri) == uri)
            card = (await client.read_resource(resource.uri)).contents[0]
            # 古いURIを再取得する場合を扱う。古いHTML自体が残る場合の再生はブラウザーテストで扱う。
            for version in ("v1", "v1.1", "v1.2", "v1.3", "v1.4", "v1.5"):
                legacy = await client.read_resource(f"ui://thai-dialogue/player-{version}.html")
                assert legacy.contents[0].text == card.text
            # 識別子が置換済みで、結果通知を受け取るHTMLが外部接続先を許可していないこと。
            assert "__PLAYER_ID__" not in card.text
            assert card.mimeType == "text/html;profile=mcp-app"
            assert "ui/notifications/tool-result" in card.text
            assert not card.meta["ui"]["csp"]["connectDomains"]
            script = [t.model_dump() for t in turns()]
            script[0]["translation_ja"] = "未公開の訳"
            result = await client.call_tool(tool.name, {"turns": script, "audio_delivery": delivery})
            assert not result.isError
            assert json.loads(result.content[0].text)["playback"] == "unconfirmed"
            assert not dest.exists()
            if delivery == "meta":
                assert [item.type for item in result.content] == ["text"]
                assert set(result.meta) == set(result.structuredContent) | {"audioBase64Parts", "wire_sha256"}
                for key in ("audio_bytes", "wav_sha256"):
                    assert result.meta[key] == result.structuredContent[key]
                # 最後の断片だけは8,192文字未満でもよい。空の断片は認めない。
                parts = result.meta["audioBase64Parts"]
                assert len(parts) > 1
                assert all(len(part) == 8192 for part in parts[:-1])
                assert 0 < len(parts[-1]) <= 8192
                encoded = "".join(parts)
            else:
                assert not result.meta
                assert [item.type for item in result.content] == ["text", "audio"]
                assert result.content[1].mimeType == "audio/wav"
                encoded = result.content[1].data
            wav = base64.b64decode(encoded, validate=True)
            # metaでは分割済みなので連結後の文字列は現れず、AudioContentでは全文が1回だけ現れる。
            assert result.model_dump_json(by_alias=True).count(encoded) == (delivery == "audio_content")
            assert result.structuredContent["audio_delivery"] == delivery
            assert result.structuredContent["audio_bytes"] == len(wav)
            assert result.structuredContent["wire_bytes"] == len(wav)
            assert result.structuredContent["wire_format"] == "wav"
            assert result.structuredContent["wav_sha256"] == hashlib.sha256(wav).hexdigest()[:16]
            assert result.structuredContent["saved"] is False
            assert encoded not in json.dumps(result.structuredContent)
            assert encoded not in result.content[0].text
            # 2経路への同時送信は拒否する。話者の交代ルールに違反してもエラー文に台本や訳を含めない。
            invalid = await client.call_tool(tool.name, {"turns": script, "audio_delivery": "both"})
            assert invalid.isError and not dest.exists()
            for turn in script:
                assert turn["text"] not in result.model_dump_json()
            assert "未公開の訳" not in result.model_dump_json()
            script[1]["speaker"] = "A"
            error = await client.call_tool(tool.name, {"turns": script})
            assert error.isError
            assert "未公開の訳" not in error.content[0].text
            assert script[0]["text"] not in error.content[0].text
            assert not dest.exists()

    asyncio.run(run())


def card_result(wav_bytes):
    """指定バイト数のモノラルWAVをMCPに渡し、元のWAV、受信した音声、転送形式、応答全体のバイト数を返す。"""
    # 44バイトのWAVヘッダーを除いた部分は、24 kHz・16ビットの1サンプルにつき2バイト。
    samples = (np.sin(np.arange((wav_bytes - 44) // 2) * 0.12) * 18000).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        stream.writeframes(samples.tobytes())
    clip = RenderedAudio(buf.getvalue(), len(samples) / 24000, [])
    assert len(clip.wav) == wav_bytes

    async def run():
        server = create_server(renderer=SimpleNamespace(render=lambda request: clip))
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool(
                "synthesize_thai_dialogue", {"turns": [t.model_dump() for t in turns()]}
            )

    result = asyncio.run(run())
    assert not result.isError
    assert [item.type for item in result.content] == ["text"]
    payload = base64.b64decode("".join(result.meta["audioBase64Parts"]), validate=True)
    assert result.meta["wire_bytes"] == len(payload)
    # サイズ判定には音声に加え、テキスト、配列、メタデータを含む応答JSON全体のUTF-8バイト数を使う。
    size = len(result.model_dump_json(by_alias=True, exclude_none=True).encode("utf-8"))
    return clip.wav, payload, result.meta["wire_format"], size


# 圧縮の境界値、1サンプル超過、実際に問題が起きた約18.81秒、上限の30秒の順に試す。
@pytest.mark.parametrize("wav_bytes", [720_000, 720_002, 902_924, 1_440_044])
def test_card_result_fits_codex_event_and_preserves_samples(wav_bytes):
    """各テスト波形でMCP応答全体が1 MiB以下に収まり、PCMの全サンプルが元のWAVと一致すること。

    720,000バイトちょうどならWAVをそのまま返す。それを超える3例では、元のWAVより小さい
    FLACになり、復号後も24 kHzかつサンプル値が完全に一致することを求める。
    """
    if wav_bytes > 720_000:
        sf = pytest.importorskip("soundfile")
    wav, payload, fmt, size = card_result(wav_bytes)
    assert size <= 1024 * 1024
    if wav_bytes == 720_000:
        assert fmt == "wav" and payload == wav
    else:
        assert fmt == "flac" and len(payload) < len(wav)
        decoded, rate = sf.read(io.BytesIO(payload), dtype="int16")
        assert rate == 24000
        np.testing.assert_array_equal(decoded, np.frombuffer(wav, dtype="<i2", offset=44))


def test_without_flac_large_wav_is_intact_but_can_exceed_codex_event(monkeypatch):
    """soundfileがない場合、902,924バイトのWAVは保持されるが応答全体は1 MiBを超えること。"""
    monkeypatch.setitem(sys.modules, "soundfile", None)
    wav, payload, fmt, size = card_result(902_924)
    assert fmt == "wav" and payload == wav
    assert size > 1024 * 1024


def test_player_uri_tracks_packaged_html_only(tmp_path, monkeypatch):
    """再生カードのURIが、サーバー起動時に読み込んだplayer.htmlの全バイトから決まること。

    同じHTMLなら発話の秒数、生成回数、サーバーが違ってもURIは同じになる。
    CSSだけを変更すると、起動済みのサーバーは以前のURIとHTMLを維持し、次に起動した
    サーバーは新しいURIを通知する。変更前のURIからも現在のカードを取得できる。
    """
    source = Path(__file__).parents[1] / "src/thai_dialogue_mcp/player.html"
    original = source.read_bytes()
    # 見た目を変えないCSSコメントでもファイルの内容は変わる。変更するのは一時ディレクトリ内だけ。
    updated = original.replace(b"</style>", b"/* new CSS */</style>")
    path = tmp_path / "player.html"
    monkeypatch.setattr("thai_dialogue_mcp.server.files", lambda package: tmp_path)

    async def check(server, expected, old_uri=None):
        # サーバーが返す値から期待値を作らず、識別子を埋め込む前のHTMLから独立に計算する。
        digest = hashlib.sha256(expected).hexdigest()
        uri = f"ui://thai-dialogue/player-{digest}.html"
        async with create_connected_server_and_client_session(server) as client:
            tools = (await client.list_tools()).tools
            # どちらかの参照を持つ全ツールが対象。片方のキーが欠けていたり、対象が0件なら失敗する。
            cards = [
                t for t in tools
                if (t.meta or {}).get("ui") or "openai/outputTemplate" in (t.meta or {})
            ]
            assert cards
            for tool in cards:
                assert tool.meta["ui"]["resourceUri"] == tool.meta["openai/outputTemplate"] == uri
            card = (await client.read_resource(uri)).contents[0]
            # URIには64文字すべて、画面の「受信診断」には同じ値の先頭12文字だけを使う。
            assert card.text == expected.decode().replace("__PLAYER_ID__", digest[:12])
            assert f"受信診断 · {digest[:12]}" in card.text
            if old_uri:
                assert uri != old_uri
                # 変更前のURIでも、本文・MIMEタイプ・通信制限などのメタデータは現在のカードと同一。
                fallback = (await client.read_resource(old_uri)).contents[0]
                assert fallback.text == card.text
                assert fallback.mimeType == card.mimeType and fallback.meta == card.meta
            # 音声生成を2回繰り返しても、方式一覧が返すカードのURIが変化しないこと。
            for _ in range(2):
                result = await client.call_tool(
                    "synthesize_thai_dialogue", {"turns": [t.model_dump() for t in turns()]}
                )
                assert not result.isError
                options = await client.call_tool("list_tts_providers", {})
                assert json.loads(options.content[0].text)["player_uri"] == uri
        return uri

    def server(seconds):
        return create_server(renderer=FakeEngine(seconds), output_dir=tmp_path)

    path.write_bytes(original)
    # 6秒と7秒の発話で音声の長さを変える。先に起動したサーバーへの問い合わせはHTMLの差し替え後に行う。
    running = server(6)
    uri = asyncio.run(check(server(7), original))
    path.write_bytes(updated)
    assert asyncio.run(check(running, original)) == uri
    asyncio.run(check(server(6), updated, uri))


def test_flac_matches_cached_player_checks_on_both_bridges(tmp_path):
    """以前のカードがmetaとstructuredContentのどちらを参照しても、受信したFLACを照合できること。

    12秒の発話2回で圧縮対象のWAVを作る。両経路のaudio_bytesとwav_sha256は受信したFLACの
    バイト数とSHA-256の先頭16文字に一致し、元のWAVの値はoriginal_wav_*に残る。
    """
    pytest.importorskip("soundfile")

    async def run():
        server = create_server(renderer=FakeEngine(12), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            args = {"turns": [t.model_dump() for t in turns()], "save_files": False}
            result = await client.call_tool("synthesize_thai_dialogue", args)
            assert not result.isError and [item.type for item in result.content] == ["text"]
            original = json.loads(result.content[0].text)
            encoded = "".join(result.meta["audioBase64Parts"])
            payload = base64.b64decode(encoded, validate=True)
            assert payload.startswith(b"fLaC") and len(payload) < original["audio_bytes"]
            digest = hashlib.sha256(payload).hexdigest()[:16]
            for view in (result.meta, result.structuredContent):
                assert view["audio_bytes"] == view["wire_bytes"] == len(payload)
                assert view["wav_sha256"] == result.meta["wire_sha256"] == digest
                assert view["original_wav_bytes"] == original["audio_bytes"]
                assert view["original_wav_sha256"] == original["wav_sha256"]
            # 照合用の数値は両方に必要だが、音声の断片をstructuredContentに二重に入れない。
            assert "audioBase64Parts" not in result.structuredContent
            assert not list(tmp_path.iterdir())

    asyncio.run(run())


def test_explicit_save_keeps_timeline_only_in_json(tmp_path):
    """保存指定時は一時ディレクトリのWAVが応答音声と一致し、発話記録が同名のJSONだけに入ること。

    テキスト応答にはturnsを含めず、保存したJSONの先頭の発話は入力の本文に、
    最後の発話の終了時刻は応答の音声秒数に一致することを求める。
    """
    async def run():
        server = create_server(renderer=FakeEngine(6), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            args = {"turns": [t.model_dump() for t in turns()], "save_files": True}
            result = await client.call_tool("synthesize_thai_dialogue", args)
            assert not result.isError
            meta = json.loads(result.content[0].text)
            assert meta["saved"] and "turns" not in meta
            wav = next(tmp_path.glob("*.wav"))
            assert str(wav) == meta["audio_path"]
            assert wav.read_bytes() == base64.b64decode("".join(result.meta["audioBase64Parts"]))
            saved = json.loads(wav.with_suffix(".json").read_text())
            assert saved["turns"][0]["text"] == args["turns"][0]["text"]
            assert saved["turns"][-1]["end_seconds"] == meta["duration_seconds"]

    asyncio.run(run())


def test_save_failure_returns_audio_without_partial_files(tmp_path, monkeypatch):
    """JSONの書き込みに失敗しても音声を返し、保存先に途中のファイルを残さないこと。

    応答はsavedが偽でsave_errorがwrite_failedとなり、音声の分割データを含む。
    audio_pathや例外内の非公開パスはテキスト応答に出さない。
    """
    def fail_write(*args, **kwargs):
        raise OSError("private path")

    async def run():
        server = create_server(renderer=FakeEngine(6), output_dir=tmp_path)
        async with create_connected_server_and_client_session(server) as client:
            monkeypatch.setattr(type(tmp_path), "write_text", fail_write)
            args = {"turns": [t.model_dump() for t in turns()], "save_files": True}
            result = await client.call_tool("synthesize_thai_dialogue", args)
            assert not result.isError
            meta = json.loads(result.content[0].text)
            assert not meta["saved"] and meta["save_error"] == "write_failed"
            assert "audio_path" not in meta and "private path" not in result.content[0].text
            assert result.meta["audioBase64Parts"]
            assert not list(tmp_path.iterdir())

    asyncio.run(run())
