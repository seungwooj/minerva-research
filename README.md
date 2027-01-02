# minerva-research

**[M4-C 전략 가설 초안](docs/m4c.md)** — `.venv/bin/python check_protocol.py`로 다섯 가설과 비교 계획을 검사한다. 실제 연구 표본과 정식 등록은 대기 중이다.

**[M4-B 기술적 지표](docs/m4b.md)** — `.venv/bin/python -m minerva_data.indicators`로 합성 분봉 지표와 가용 시각을 확인한다.

**[M4-A 다종목 백테스트](docs/m4a.md)** — `.venv/bin/python -m minerva_sim.research`로 합성 2종목의 공동 원장을 재현한다. [M4-A~G 로드맵](docs/roadmap.md)

**M3 합성 모의 체결 검증 통과** — `.venv/bin/python -m minerva_sim`으로 [비용별 원장과 대사 결과](docs/m3.md)를 재현한다. [D04](docs/m2.md)는 품질 시험 전용이다.

미국과 한국 주식의 가격·거래량을 바탕으로 당일매매, 스윙, 중장기 전략을 동등하게 연구한다. 개별 전략과 시장 상황에 따라 여러 전략을 함께 운용하는 포트폴리오를 비교해 비용과 위험을 감안한 성과가 재현되는지 검증한다.

[전략 조합 설계](docs/portfolio.md)에서는 전략별 보유 기간, 공동 자금 배분, 시장 국면 전환과 현금 보유를 다룬다. 미국 1분봉은 첫 데이터 품질 시험용이며 전략의 우선순위를 정하지 않는다.

M1-A Python 환경과 M1-B 에이전트 협업 절차를 로컬에서 검증했다. [이슈 #5 인계 기록](docs/handoffs/5.md)에서 검토 결과와 재개 위치를 확인한다. 실제 시세 수집과 전략 검증은 시작하지 않았다.

| 문서 | 확인할 내용 |
|---|---|
| [AGENTS.md](AGENTS.md) | 작업 범위와 금지 사항 |
| [역할](agents) · [업무 지침](instructions) · [스킬](skills) | 도구에 종속되지 않는 공통 원본 |
| [요구사항](docs/requirements.md) | 목표와 인수 기준 |
| [아키텍처](docs/architecture.md) | 데이터 흐름, 저장 규칙, 장애 처리 |
| [에이전트 운영 설계](docs/agents.md) | 역할별 지침, 스킬, 위임과 결과 검토 |
| [스킬 명세](docs/skills.md) | 역할별 절차와 검사 기준 |
| [협업 워크플로](docs/workflow.md) | 배정, 인계, 반려, 최종 평가 |
| [기억 관리](docs/memory.md) | 기록 소유권과 세션 복구 |
| [검증 계획](docs/validation.md) | 가설 등록부터 후보 판정까지 |
| [로드맵](docs/roadmap.md) | 단계별 의존성과 완료 조건 |
| [M0 설계 검토](docs/m0-review.md) | 요구사항별 확인 근거와 확정된 초기 연구 범위 |
| [프로젝트 현황](docs/status.md) | 다음 결정, 작업 목록, 위험과 변경 이력 |

실거래 시스템과 연결하지 않는다. 모든 연구 결과는 해당 데이터와 가정에서 얻은 과거 관측치로 해석한다.

## M1-A 환경 재현

[pyproject.toml](pyproject.toml)에 Python 호환 범위와 의존성을 정의한다. Python 3.14.11 이상의 3.14 계열을 먼저 설치한다. pip는 설치 시 버전 호환성을 검사한다. 시스템 시간대 데이터에 America/New_York이 필요하다. 프로젝트 루트에서 실행한다.

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: .
.venv/bin/python -m pip check
.venv/bin/python check_environment.py
.venv/bin/python -m unittest discover -s tests -v
```

설치 후 검증에는 네트워크나 인증 정보가 필요 없다. AAPL과 MSFT 이름을 붙인 합성 봉을 임시 Parquet에 쓰고 새 DuckDB 연결로 읽는다. 정상 출력은 `OK: 8 synthetic 1-minute bars (UTC, OHLCV)`이며 종료 시 임시 파일을 정리한다. 테스트는 2024년 3월 8일과 11일 뉴욕 오전 9시 30분이 각각 UTC 14시 30분과 13시 30분으로 저장되는지, 거래량 변경과 시간대 손실을 거부하는지 확인한다.
