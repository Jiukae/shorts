# #05 화산이 번개를 치는 이유 (화산 번개, 몰랐지구)

- 결과물: [`output/05_volcanic_lightning_v1.mp4`](../../output/05_volcanic_lightning_v1.mp4) (1080×1920, 30fps, 21.4초, -14 LUFS)
- 미리보기 컷 시트: [`output/05_volcanic_lightning_v1_contact.jpg`](../../output/05_volcanic_lightning_v1_contact.jpg) (1초 간격)
- 음성: `ko-KR-InJoonNeural`, 피치 -2Hz, 속도 +30%, 문장 사이 0.06초, 쉼표 쉼 0.06~0.1초
- 소리: 내레이션 + 효과음(휙·쿵·띵·천둥)만. 배경음악 없음(`"bgm": false`, 업로드할 때 직접 넣기)
- 화면: `tools/volcano.py` (샷 타입 `volcano`). 실제 사진 1장, 실제 위성 영상 1개, 나머지는 코드로 그린 설명 장면

#04에서 정한 형식을 그대로 따름: 0초부터 큰 훅 자막, 2초 뒤 상단 제목, 엔드카드 없음, 마지막 장면이 첫 장면 구도로 돌아가 반복 재생과 이어짐, 하단 15%에는 글자 없음.

## 1. 대본과 시간대별 구성

| 시간 | 내레이션 | 화면 |
|---|---|---|
| 0.0–1.3 | **화산이 번개를 칩니다.** | 실제 사진(1982년 갈룽궁 화산의 번개). 확대된 채로 시작해 0.3초 만에 빠지며 번개가 번쩍임(천둥). 큰 훅 자막 "화산이 / 번개를 칩니다" |
| 1.3–4.4 | 폭발하는 화산재 속에서, 알갱이들이 서로 마구 **부딪히거든요**. | 확대한 화산재 속(※ 확대한 모습). 아래에서 붉게 달아오른 구름, 빠르게 솟는 돌 알갱이와 불티, 곳곳에서 작은 충돌 불꽃. 큰 알갱이 두 개가 양쪽에서 날아와 3.6초에 쾅 부딪힘(쿵, "쾅! 부딪힘") |
| 4.4–7.3 | 그러면 **정전기가** 쌓이다가, 순간 **번쩍!** 번개가 됩니다. | 알갱이들에 + / - 전기 표시가 생기며 두 무리로 갈라지고 빛무리가 커짐("정전기 쌓임"). 6.1초 두 무리 사이로 번개가 치고 화면 전체가 하얗게 번쩍(천둥) |
| 7.3–9.3 | 이런 번개를 **더러운 뇌우라고** 부르기도 해요. | 첫 장면의 실제 사진, 왼쪽 번개로 다가감. "더러운 뇌우 / dirty thunderstorm" |
| 9.3–12.5 | 화산재 기둥이 높이 솟아 **얼음이** 생기면, 번개는 **훨씬** 세지고요. | 밤의 화산 옆모습. 분화구 근처의 작은 번개 → 화산재 기둥이 솟아 "0°C · 얼음이 생기는 높이" 점선을 넘음 → 10.5초 얼음 알갱이가 반짝이고 화면이 위쪽으로 확대 → 11.7초 기둥 꼭대기에 큰 번개 세 줄기(천둥, "번개 훨씬 강해짐") |
| 12.5–16.7 | 2022년 통가 화산 폭발에서는, 분당 **2,600번이** 넘는 번개가 쳤습니다. | 실제 위성 영상(GOES-17, 2022년 1월 15일): 화산재 구름이 바다 위로 터져 퍼지는 모습. 14.5초 "분당 번개" 숫자가 0에서 **2,615번**까지 올라감(띵) |
| 16.7–18.8 | 기록상 **가장 강력한** 번개 폭풍이었죠. | 막대그래프: 1999년 미국 뇌우 993번 vs 2022년 통가 화산 2,615번. 17.4초 왕관과 "역대 1위", "약 2.6배"(쿵) |
| 18.8–21.4 | 화산은 불만 뿜는 게 아니라, **번개도** 칩니다. | 첫 장면의 실제 사진으로 돌아옴. 20.2초 번개가 번쩍(천둥)하고 첫 프레임 구도로 다가가며 끝남 → 반복 재생과 이어짐 |

- 장면 전환 간격 2.0~4.2초, 장면 안에서도 0.5~1.5초마다 확대·이동·번쩍임
- 0.2초 넘는 무음 없음(끝의 0.3초 여유만)

## 2. 사실 확인

| 내용 | 근거 |
|---|---|
| 화산재 알갱이가 분화구 근처에서 서로 부딪히고 문질러지며 전기를 띠고(마찰 대전), 이것이 화산 번개를 만든다 | [USGS Volcanic Ash: Volcanic Lightning](https://volcanoes.usgs.gov/volcanic_ash/lightning.html) |
| 화산재 기둥이 물이 어는 높이까지 올라가 얼음이 생기면, 뇌우처럼 얼음 알갱이끼리 전기를 띠어 번개가 훨씬 강해진다 | 같은 USGS 자료, [USGS 2023 science snippet](https://www.usgs.gov/news/science-snippet/tongas-hunga-eruption-produced-most-intense-lightning-ever-recorded) |
| 화산 번개를 "더러운 뇌우(dirty thunderstorm)"라고 부르기도 함 | USGS Volcanic Lightning |
| 2022년 1월 15일 통가 훙가 화산 폭발: 번개가 최대 분당 2,615번(약 5분간), 모두 약 19만 2천 번. 기록상 가장 강력한 번개 폭풍 | USGS science snippet, [AGU 보도자료 (2023)](https://news.agu.org/press-release/tongas-hunga-eruption-produced-the-most-intense-lightning-ever-recorded) (Geophysical Research Letters 논문, USGS 화산관측소 주도) |
| 이전 최고 기록: 1999년 미국 남부 뇌우의 분당 993번 → 약 2.6배 | AGU 보도자료 |

화면에 대한 주의:
- 실제 사진과 위성 영상에는 번개를 그려 넣지 않음. 사진 속 원래 번개만 밝기를 올려 번쩍이게 함
- 알갱이·전기·화산 옆모습 장면은 설명용 그림. + / - 무리의 위치(왼쪽 위·오른쪽 아래)는 갈라진다는 것만 보여 주는 그림이고 실제 전하 배치를 뜻하지 않음
- 내레이션은 "2,600번이 넘는", 화면 숫자는 기록값 2,615번

## 3. 사용한 자료와 라이선스
- 실제 사진: 1982년 인도네시아 갈룽궁 화산 분화 중의 번개, R. Hadian / USGS (`assets/real/galunggung_1982_usgs_pd.jpg`, Wikimedia Commons "File:Galunggung.jpg", NOAA 웹사이트 출처). **퍼블릭 도메인**. 화면 아래에 "1982년 인도네시아 갈룽궁 화산 · R. Hadian / USGS" 표기
- 실제 위성 영상: NOAA GOES-17 / NASA, 2022년 1월 15일 통가 훙가 화산 폭발 (`assets/real/hunga_tonga_goes17_20220115_noaa_nasa_pd/frame0~8.jpg`, Wikimedia Commons "File:GOES 17 Hunga Tonga Eruption.gif"의 1280px 프레임, NASA Worldview). **퍼블릭 도메인**. 화면에 "NOAA GOES-17 / NASA" 표기. 원본 왼쪽 위의 로고는 잘라 냄
- 설명 장면, 번개, 글자(`tools/volcano.py`), 효과음(`tools/audio.py`, 천둥 포함)은 모두 코드로 직접 만듦. 배경음악은 영상 파일에 없음
- 폰트: Pretendard (SIL OFL 1.1)
- AI로 생성한 장면 없음
- 사진 후보 중 유명한 2009년 리다우트 화산 번개 사진(Bretwood Higman)은 퍼블릭 도메인이 아니라서 쓰지 않음

## 4. 업로드 메타데이터 제안
- 제목: `화산이 번개를 치는 이유`
- 설명란:
```
화산은 불과 용암만 뿜는 게 아닙니다. 폭발하는 화산재 속에서는 번개도 칩니다.
화산재 알갱이끼리 부딪혀 정전기가 쌓이고, 기둥이 높이 솟아 얼음이 생기면 번개는 더 강해져요.
2022년 통가 화산 폭발에서는 분당 최대 2,615번의 번개가 기록됐습니다. (역대 가장 강력한 번개 폭풍)

📷 사진: 1982년 인도네시아 갈룽궁 화산, R. Hadian / USGS (퍼블릭 도메인)
🛰️ 위성 영상: NOAA GOES-17 / NASA (퍼블릭 도메인)
📚 출처: USGS, AGU

#화산 #번개 #지구 #과학 #몰랐지구 #쇼츠
```
- 첫 댓글: `화산이 터질 때 하늘까지 이렇게 번쩍인다니 ⚡ 여러분이 제일 보고 싶은 화산은 어디인가요? (사진으로만 봐요 😅)`

## 5. 다시 만들기
```
P=projects/05_volcanic_lightning
python tools/tts.py $P              # build/narration.wav, build/timeline.json
python tools/render.py $P --plan    # build/cuts.json (장면 시작, 효과음 시각)
python tools/audio.py $P            # build/mix.wav
python tools/render.py $P           # build/video.mp4
ffmpeg -i $P/build/video.mp4 -i $P/build/mix.wav -map 0:v -map 1:a -c:v copy \
  -af loudnorm=I=-14:TP=-1.5:LRA=11 -c:a aac -b:a 192k -ar 48000 -shortest -movflags +faststart \
  output/05_volcanic_lightning_v1.mp4
```
