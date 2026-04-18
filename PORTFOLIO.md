# Portfolio README 개선 작업 기록

**날짜**: 2026-04-18  
**목적**: 해외 원격 퀀트 개발자 포지션 지원용 GitHub 포트폴리오 개선

---

## 작업 목록

### 1. RVOL Universe 언급 추가
- `README.md` Architecture 섹션에 universe selection 로직 설명 추가
- 매 사이클마다 Binance 24h quote volume 기준 top-20 선정, 종목별 24h RVOL 계산 설명

**버그 수정 병행**:  
탐색 중 `relative_volume_24h()`가 `daily_ohlcv`(1d 봉)를 쓰고 있었으나 의도는 1h 봉 기반 25–200시간 baseline임을 확인 → 수정

| 파일 | 변경 내용 |
|---|---|
| `shared/indicators.py` | `daily_ohlcv` → `hourly_ohlcv`, docstring "days" → "hours" |
| `orchestrator/scheduler.py` | `scan("1d")` → `scan("1h")`, `daily_df` → `hourly_df` |
| `README.md` | "25–200 day baseline" → "25–200 hour baseline" |

---

### 2. README 도입부 강화 (3순위 a, b)
- 첫 줄에 "running live on Binance USDM Futures" + "2+ years OOS validation" 명시
- 배지 3개 추가: Python 3.11 / live-production / Binance Futures

---

### 3. OOS Sharpe 신뢰성 설명 추가 (1순위)
ReversionV9 standalone Sharpe 4–10 수치가 리뷰어의 첫 의심을 유발할 수 있어 선제 대응.

`README.md`에 "Note on Sharpe values" 섹션 추가:
1. 계산 기준: per-trade 수익률 기반, 실제 거래 빈도로 연율화 (`√trades_per_year`)
2. Regime-gated idle 효과: bear regime 외 거래 없음 → 포지션 없는 기간 수익률 0 → 분모(std) 축소 → Sharpe 상승
3. 수수료 미반영 고지
4. Combined Sharpe(1.0–2.0)가 더 보수적이고 대표적인 수치임을 명시

---

### 4. UNIUSDT "mixed" 설명 각주 추가 (3순위 c)
```
UNIUSDT underperforms on the combined metric due to lower baseline liquidity and
fewer qualifying regime hours; kept in the validation set as a stress-test asset.
```

---

### 5. Equity Curve 이미지 생성 (2순위 a)

`combined_multi_asset.py`에 시각화 기능 추가:

| 함수 | 역할 |
|---|---|
| `build_equity_curve(trades, df_1h)` | 거래 exit_date 기준 step-function equity curve + B&H curve 생성 |
| `save_equity_curves(asset_results, out_path)` | 2×2 subplot PNG 저장 (matplotlib 없으면 graceful skip) |

CLI 인자 추가: `--start`, `--end`, `--no-plot`

실행 결과 (`images/oos_equity_curves.png` 생성):

| Asset | Strategy Return | Sharpe | B&H Return | vs B&H |
|---|---|---|---|---|
| ETHUSDT | +109.8% | 1.20 | -8.3% | +118.1% |
| BTCUSDT | +117.7% | 1.67 | +60.8% | +56.9% |
| SOLUSDT | +343.1% | 2.15 | -18.4% | +361.5% |
| UNIUSDT | +120.7% | 0.97 | -51.5% | +172.3% |

`README.md`에 이미지 참조 추가: `![OOS Equity Curves](images/oos_equity_curves.png)`

---

### 6. Reproducing OOS Results 섹션 추가 (2순위 b)

채용자가 재현 가능성을 확인할 수 있도록:
1. 데이터 요건 (Binance 1h/4h OHLCV, `data/fetcher.py` 자동 처리)
2. 실행 명령 (`python combined_multi_asset.py --start 2024-01-01 --end 2026-04-01`)
3. 출력 위치 (stdout 요약 + `images/` + `validation/results/`)
4. 예상 실행 시간 (~5분, GPU 불필요)

---

### 7. LICENSE 파일 추가 (2순위 c)
MIT License, Copyright 2026 Youngjun Kwon

---

## 수정된 파일 목록

| 파일 | 유형 |
|---|---|
| `README.md` | 수정 |
| `combined_multi_asset.py` | 수정 (시각화 + CLI 인자) |
| `shared/indicators.py` | 버그 수정 (1d→1h) |
| `orchestrator/scheduler.py` | 버그 수정 (1d→1h) |
| `images/oos_equity_curves.png` | 신규 생성 |
| `images/.gitkeep` | 신규 |
| `LICENSE` | 신규 |
