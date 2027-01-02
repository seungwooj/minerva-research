# M4-B 기술적 지표와 관측 시점

[이슈 #17](https://github.com/seungwooj/minerva-research/issues/17)은 [M4-A](m4a.md)의 synthetic-v1을 입력으로 사용한다. 6분짜리 합성 세션이므로 기본 기간 3은 계산 검사용이다. 매매 조건이나 최적 기간은 정하지 않았다.

## 실행

```sh
.venv/bin/python -m minerva_data.indicators --split explore
.venv/bin/python -m minerva_data.indicators --split validation --minutes 2 --period 2 --lag-seconds 5
.venv/bin/python -m unittest discover -s tests -p 'test_indicator*.py'
```

첫 실행은 합성 파일이 없을 때만 두 분할을 생성한다. 지정한 분할에서 종목별·세션별로 상태를 초기화한다. 결과는 JSON으로 출력하며 입력 버전과 분할, 집계 분 수, 지표 기간, 지연 초를 기록한다. 첫 명령은 24행, 두 번째 명령은 12행을 생성한다. 가격은 센트, 거래량은 주 단위다.

## 봉 완성과 지표

[계산 모듈](../minerva_data/indicators.py)의 calculate에는 종목 하나의 한 세션을 시작 분부터 시간순으로 전달한다. 연속한 1분봉을 첫 시각부터 묶어 최초 시가·최고가·최저가·최종 종가·거래량 합을 구한다. 마지막 불완전 묶음은 출력하지 않는다. 내부 누락, 중복, 역순, 다른 날짜 혼합은 중단한다. 시작·종료 분 자체의 누락은 상위 로더가 등록된 세션과 대조한다.

| 필드 | 계산 기준 |
|---|---|
| sma, volume_sma | 현재 완성 봉 포함 최근 N개 종가와 거래량의 산술평균 |
| ema | 첫 N개 종가 평균으로 시작해 계수 2/(N+1) 적용 |
| upper, lower | 종가 평균 ± 모집단 표준편차의 2배 |
| rsi | 최초 N개 종가 변화의 평균 상승·하락폭으로 시작해 Wilder 방식으로 갱신한다. 두 평균이 모두 0이면 50이다 |
| donchian_high, donchian_low | 현재 봉을 제외한 직전 N개 최고가와 최저가 |
| vwap | 세션 시작부터 원본 1분봉의 (고가+저가+종가)/3을 거래량으로 가중한 근삿값이다. 체결별 VWAP과 차이가 있을 수 있다 |

예열 전과 누적 거래량 0에서의 VWAP은 null이다. RSI와 채널은 N+1번째 완성 봉부터, 평균과 밴드는 N번째부터 제공한다. 집계 주기를 바꿔도 같은 시점의 누적 VWAP은 같다.

## 미래 정보 차단

start는 포함, end는 제외한다. available_at은 end에 고정 지연을 더한 합성 가정이다. 예를 들어 14시 30분 UTC에 시작하는 3분봉에 지연 5초를 적용하면 14시 33분 05초부터 사용할 수 있다. as_of에는 같은 종목·세션·주기의 시간순 결과만 전달한다. 판단 시각까지 공개된 마지막 봉을 반환하고 없으면 None을 반환한다. 실제 공급 지연을 추정하거나 체결을 실행하지 않는다.

[독립 손계산](../tests/test_indicator_reference.py)과 [경계 검사](../tests/test_indicators.py)는 가격 변경, 입력 길이별 과거 값 일치, 집계와 공개 시각을 확인한다. 실자료, 일·주봉 간 이월, 기업행동 보정, 전략 성과는 미검증이다. M4-C의 실험 등록에는 #15의 연구 표본이 필요하다.
