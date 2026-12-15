"""Original, synthetic demo lyrics. No network or Spotify interaction."""

import time

from .lyrics import LyricsResult, parse_lrc
from .models import PlaybackSnapshot, PlaybackState, Track


DEMO_TRACK = Track("lyricode:demo", "A light in the terminal", "Lyricode · original demo", "Local sessions", 72)
DEMO_LRC = """[00:02.00] I leave a light inside the window
[00:07.00] and you bring the morning home
[00:12.00] when the city falls asleep
[00:16.00] we keep a little dream awake
[00:21.00]
[00:24.00] your heart is all the sound I need
[00:29.00] and every quiet word can glow
[00:34.00] I don't need a map to find you
[00:39.00] you're the place I call my own
[00:44.00]
[00:47.00] if the stars forget to shine
[00:51.00] we will make a softer light
[00:56.00] let the silence hold us closer
[01:01.00] and our story fill the night
[01:07.00]
"""
DEMO_LYRICS = LyricsResult("synced", parse_lrc(DEMO_LRC), "Original demo · word timing estimated", "local demo")

KO_DEMO_LRC = """[00:02.00] 창가에 작은 불을 켜 두면
[00:07.00] 네가 아침을 데려와
[00:12.00] 도시가 깊이 잠든 밤
[00:16.00] 우리는 작은 꿈을 깨워 둬
[00:21.00]
[00:24.00] 네 심장 소리면 충분해
[00:29.00] 조용한 말도 빛날 수 있어
[00:34.00] 너를 찾는 데 지도는 필요 없어
[00:39.00] 네 곁이 내가 돌아갈 곳이야
[00:44.00]
[00:47.00] 별들이 빛나는 법을 잊어도
[00:51.00] 우린 더 부드러운 빛을 만들 거야
[00:56.00] 고요 속에서 한 걸음 더 가까이
[01:01.00] 우리 이야기가 밤을 채워
"""

JA_DEMO_LRC = """[00:02.00] 窓辺に小さな灯りをともす
[00:07.00] 君が朝を連れてくる
[00:12.00] 街が眠りにつくころ
[00:16.00] 小さな夢をそっと起こしておく
[00:21.00]
[00:24.00] 君の鼓動が聞こえればいい
[00:29.00] ひそかな言葉にも光が宿る
[00:34.00] 君を見つけるのに地図はいらない
[00:39.00] 君のそばが帰る場所
[00:44.00]
[00:47.00] 星が輝き方を忘れても
[00:51.00] もっとやわらかな光をつくろう
[00:56.00] 静けさの中であと一歩近く
[01:01.00] ふたりの物語が夜を満たす
"""

DEMO_TRANSLATIONS = {
    "ko": ("터미널에 켜 둔 빛", "Lyricode · 자체 제작 데모", "로컬 세션", KO_DEMO_LRC),
    "ja": ("ターミナルの灯り", "Lyricode · オリジナルデモ", "ローカルセッション", JA_DEMO_LRC),
}


class DemoPlayback:
    def __init__(self, language: str = "en"):
        self.track, self.lyrics = DEMO_TRACK, DEMO_LYRICS
        if language in DEMO_TRANSLATIONS:
            title, artist, album, lrc = DEMO_TRANSLATIONS[language]
            self.track = Track(f"{DEMO_TRACK.id}:{language}", title, artist, album, DEMO_TRACK.duration_seconds)
            self.lyrics = LyricsResult("synced", parse_lrc(lrc), DEMO_LYRICS.message, DEMO_LYRICS.source)
        self.anchor = time.monotonic()
        self.base = 0.0
        self.paused = False

    def position(self):
        elapsed = 0 if self.paused else time.monotonic() - self.anchor
        return (self.base + elapsed) % self.track.duration_seconds

    def pause(self):
        self.base = self.position()
        self.anchor = time.monotonic()
        self.paused = not self.paused

    def seek(self, delta: float):
        self.base = max(0, min(self.track.duration_seconds - 0.01, self.position() + delta))
        self.anchor = time.monotonic()

    def snapshot(self):
        return PlaybackSnapshot(PlaybackState.PAUSED if self.paused else PlaybackState.PLAYING, self.track, self.position(), time.monotonic(), 0)
