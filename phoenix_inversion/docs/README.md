# PHOENIX INVERSION ENGINE

Inversão sísmica Bayesiana baseada em **Buland & Omre (2003)**, com aceleração
opcional por GPU (CUDA em NVIDIA®; MPS em Apple Silicon via PyTorch) e fallback
integral em NumPy/SciPy.

## Funcionalidades

| Funcionalidade | Módulo |
|---|---|
| Wavelets Ricker, Ormsby, passa-banda + rotação de fase | `src/wavelet_engine.py` |
| Estimativa de wavelet multi-traço / multi-poço | `src/wavelet_engine.py` |
| Modelagem de baixa frequência (proporcional, paralela, Gaussiana) | `src/low_frequency_model.py` |
| Inversão acústica Bayesiana (impedância + incerteza P10/P90) | `src/acoustic_inversion.py` |
| Inversão elástica Bayesiana AVO (Vp, Vs, ρ) | `src/elastic_inversion.py` |
| Classificação Bayesiana de fácies (PDFs multivariadas) | `src/facies_classification.py` |
| QC com poços (correlação, RMSE, relatório) | `src/qc_tools.py` |
| Modelos sintéticos em camadas para validação | `src/synthetic.py` |

## Física

O problema direto é linear no logaritmo das propriedades:

```
d = W · R · m + e        m = ln(Z)            (acústica)
d_θ = W · (c₁D | c₂D | c₃D) · m + e           (elástica, Aki-Richards)
```

Com priori gaussiana `m ~ N(μ_m, Σ_m)` (covariância exponencial) a posteriori é
analítica:

```
μ_post = μ_m + Σ_m Gᵀ (G Σ_m Gᵀ + Σ_e)⁻¹ (d − G μ_m)
Σ_post = Σ_m − Σ_m Gᵀ (G Σ_m Gᵀ + Σ_e)⁻¹ G Σ_m
```

A incerteza posterior alimenta os percentis P10/P90 da impedância.

## Executar

```bash
# demonstração
python -m phoenix_inversion.examples.demo

# testes
python -m pytest phoenix_inversion/tests -q
```

## Integração com o Digital Twin

O backend FastAPI do PETRO TWIN expõe o engine em:

- `POST /api/phoenix/acoustic` — inversão acústica sintética parametrizável
- `POST /api/phoenix/elastic` — inversão elástica AVO
- `POST /api/phoenix/facies` — classificação de fácies sobre o resultado elástico

A aba **Phoenix Inversion** do Control Room consome esses endpoints e
visualiza os resultados com Plotly.

## GPU

`pip install torch` habilita CUDA/MPS automaticamente (`use_gpu=True` no
`PhoenixInversionConfig`). Sem torch, o solver usa Cholesky do SciPy.
