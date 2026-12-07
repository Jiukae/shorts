# shorts

AI 기반 정보형 유튜브 쇼츠 제작 파이프라인.

| # | 주제 | 결과물 | 상태 |
|---|---|---|---|
| 01 | [푸바오가 중국에 간 진짜 이유](projects/01_fubao_china/README.md) | [`output/01_fubao_china_v2.mp4`](output/01_fubao_china_v2.mp4) | v2 (피드백 반영, 검토 대기) |

## 구조
```
projects/<id>/scenes.json   대본(라인별 내레이션, 강조 단어) + 샷 목록(AI 프롬프트 / 실제 영상 구간)
projects/<id>/ai_images/    생성된 AI 키프레임 이미지
projects/<id>/ai_video/     키프레임으로 만든 2~3초 AI 동작 클립
projects/<id>/README.md     대본·구성 의도·레퍼런스 분석·사실 확인·출처
assets/real/                실제 영상/사진 (CC 라이선스, 출처는 각 프로젝트 README)
assets/fonts/               Pretendard, Black Han Sans (SIL OFL)
tools/tts.py                남성 TTS(edge-tts) + 단어 단위 타이밍
tools/gen_images.py         로컬 SDXL Lightning(CPU) + IP-Adapter로 캐릭터가 통일된 AI 키프레임 생성
tools/gen_video.py          LTX-Video(CPU)로 키프레임을 2~3초 동작 클립으로 변환
tools/render.py             1080x1920 합성: AI 동작 클립, 실제 영상 박스, 고정 제목, 큰 훅 자막, 단어 동기화 자막, 도장·발도장 연출, 엔드카드
tools/audio.py              배경음악/효과음 직접 합성 + 덕킹 믹스
output/                     최종 mp4
```

## 빌드
```bash
pip install -r requirements.txt
P=projects/01_fubao_china
python tools/tts.py $P                 # 내레이션 + timeline.json
python tools/gen_images.py $P          # AI 키프레임 (없는 것만 생성)
python tools/gen_video.py $P           # AI 동작 클립 (없는 것만 생성, CPU에서 클립당 약 8분)
python tools/render.py $P --plan       # 컷 타이밍
python tools/audio.py $P               # BGM + 효과음 + 내레이션 믹스
python tools/render.py $P              # 영상 렌더
ffmpeg -i $P/build/video.mp4 -i $P/build/mix.wav -c:v copy -af loudnorm=I=-14:TP=-1.5:LRA=11 \
  -c:a aac -b:a 192k -ar 48000 -shortest output/01_fubao_china_v2.mp4
```
또는 한 번에: `./tools/build.sh projects/01_fubao_china output/01_fubao_china_v2.mp4`
네트워크: edge-tts는 `speech.platform.bing.com`, 모델 다운로드는 `huggingface.co`(+CDN)에 접속해야 합니다.
