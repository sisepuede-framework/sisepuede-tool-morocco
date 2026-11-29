# UI text by language

Each language has a folder (`en/`, `es/`, `ar/`, `fr/`) with one file per area of
the app (`shell.yaml`, `data_input.yaml`, ...); the files of a language are
merged and must not repeat a key. English is the source text; es, ar and fr have
the same files and keys. A key missing in a language falls back to English.

The language is switched in place from the topbar, without a reload, so
nothing in the session is lost (data, runs, unsaved form values). The first
language comes from `?lang=en|es|ar|fr`, and the last choice is remembered per
browser. Arabic sets `dir="rtl"` on the page; theme.css uses logical CSS
properties, so the same stylesheet mirrors, and theme-rtl.css only adds rules
that apply under `dir="rtl"`.

## In the code (services/i18n.py)

- UI functions (`@module.ui`, built per page load): `i18n.t("area.key")`.
- Server code: pass the session language, `i18n.t("area.key", state.lang())`.
  Pages define `_t(key, **fmt)` / `_tn(key, n, **fmt)` that prefix their area,
  as in ui/page_data_input.py. Plurals: `i18n.tn(key, n, lang)`.
- Text from the app's resource files (transformer names, parameter help, card
  titles, ...): `i18n.td(kind, code, field, english_text, lang)`. English stays
  in the resource file; es/ar translate it in `data_<kind>.yaml` under
  `data.<kind>.<code>.<field>` (no English copy). Codes must not contain dots.
  Kinds: `transformers` (transformer_catalog.yaml), `params`
  (`<transformer code>.<param>` of param_schemas.yaml), `library` (NDC/LEP
  transformations), `results_groups` (card `key`), `article6`.
- Text in the page built at load is marked (`data-i18n`) and swapped by the
  browser on a switch; server-rendered outputs re-render. A `@render.ui` output
  that holds form inputs uses `@i18n.keep_inputs(state.lang)` so a switch
  doesn't redraw it and reset what the user typed (or redraws it from the
  typed values, as the Pathways editor does with `draft`).
- Values substituted into Arabic text are wrapped in invisible direction
  marks so numbers and Latin names keep their order; use `i18n.plain()` on
  text that becomes data (a default name the user can save).
- Inline styles use logical CSS (`text-align: end`, `margin-inline-start`),
  never left/right, so Arabic mirrors.
- `tests/test_i18n.py` checks that keys used in code exist, that es/ar have
  every key with the same `{placeholders}`, and that `data.*` codes exist.

## Status

| Language | Coverage | Review |
|---|---|---|---|
| English | every page in the sidebar, plus the hidden ones | source |
| Spanish | same | draft, needs review |
| Arabic (Egypt) | same | draft, needs review by an Egyptian reviewer |
| French (Morocco) | same | draft, needs review by a Moroccan reviewer |

Still English by design: sisepuede variable names, field codes and units;
category names from sisepuede attribute tables; project data from the Egypt
projects workbook; cost & benefit item names from the C&B workbook; Excel
downloads; error messages raised by services (exception text).

## Rules for translators

- Keep `{placeholders}` exactly as in English (`{label}`, `{n}`, `{total:,}`).
  `tests/test_i18n.py` checks this and that no key is missing.
- Plurals: English and Spanish use `one` / `other`; French too, but 0 is
  `one` (« 0 trajectoire »). Arabic can use `zero`,
  `one`, `two`, `few` (3–10), `many` (11–99) and `other` (100+); `other`
  is required and used for any form left out. A form may write its number
  out ("مساران") and drop `{n}`.
- Sidebar labels and table headers have little room; keep them short.
- Numbers use Western digits (0–9) in every language.
- sisepuede variable names, units and codes (e.g. `ef_agrc_...`) are not
  translated.

## Glossary

The terms to use everywhere. Arabic is Modern Standard Arabic as written in
Egyptian government climate documents; Spanish is neutral Latin American,
addressing the user as "usted". French is written as in Moroccan government
climate documents (CDN, SNBC 2050, the Ministère de la Transition
énergétique et du Développement durable): standard spelling and grammar,
Moroccan institutional terms (AFAT, CDN, SEQE, MAD), no references to
France, formal "vous". The app still covers Egypt; country names are not
changed.

| English | Español | العربية | Français (Maroc) |
|---|---|---|---|
| baseline | línea base | خط الأساس | situation de référence |
| pathway | trayectoria | مسار | trajectoire |
| transformation | transformación | تحوّل | transformation |
| transformer | transformador | محوّل | transformateur |
| run (the model) / a run | ejecutar / ejecución | تشغيل / عملية تشغيل | exécuter / exécution |
| business as usual (BAU) | escenario tendencial (short: tendencial) | سيناريو العمل كالمعتاد (short: العمل كالمعتاد) | scénario tendanciel (short: tendanciel) |
| electricity dispatch (NemoMod) | despacho eléctrico | توزيع الأحمال الكهربائية | dispatching électrique |
| NDC | NDC (contribución determinada a nivel nacional) | المساهمة المحددة وطنيًا | CDN (contribution déterminée au niveau national) |
| LEP, LTS | LEP, LTS | LEP، LTS | LEP, LTS (Maroc : SNBC) |
| MRV | MRV | القياس والإبلاغ والتحقق | MRV (mesure, notification et vérification) |
| costs & benefits | costos y beneficios | التكاليف والمنافع | coûts et bénéfices |
| workspace (saved work) | espacio de trabajo | مساحة العمل | espace de travail |
| queued / waiting / running | en cola / en espera / en curso | في قائمة الانتظار / في الانتظار / قيد التشغيل | en file d'attente / en attente / en cours |
| emissions / net emissions | emisiones / emisiones netas | الانبعاثات / صافي الانبعاثات | émissions / émissions nettes |
| fugitive emissions | emisiones fugitivas | الانبعاثات المتسربة | émissions fugitives |
| driver (of emissions) | factor | محرّك | facteur |
| credits (Article 6) | créditos | أرصدة | crédits |
| carbon price | precio del carbono | سعر الكربون | prix du carbone |
| target (NDC) | meta | هدف / مستهدف | objectif |
| magnitude | magnitud | الحجم | ampleur |
| ramp (implementation curve) | rampa de implementación | منحنى التدرّج | rampe de mise en œuvre |
| full effect | efecto completo | التأثير الكامل | plein effet |
| default | predeterminado | افتراضي | par défaut |
| advanced options | opciones avanzadas | خيارات متقدمة | options avancées |
| subsector | subsector | قطاع فرعي | sous-secteur |
| landfill | relleno sanitario | مدفن صحي | décharge contrôlée |
| (solid) waste | residuos (sólidos) | المخلفات (الصلبة) | déchets (solides) |
| manure (management) | (manejo del) estiércol | (إدارة) السماد الحيواني | (gestion du) fumier |
| greenhouse gases | gases de efecto invernadero | غازات الاحتباس الحراري | gaz à effet de serre |
| land use | uso del suelo | استخدام الأراضي | utilisation des terres |
| settlements (land category) | asentamientos | الأراضي العمرانية | établissements |
| direct air capture | captura directa de aire | احتجاز الكربون مباشرة من الهواء | captage direct dans l'air |
| septic tanks | fosas sépticas | خزانات التحليل | fosses septiques |
| final time period (of the model) | periodo final | آخر فترة زمنية في النموذج | période finale |
| AFOLU, IPPU | AFOLU, IPPU | AFOLU، IPPU | AFAT, PIUP |
| carbon tax | impuesto al carbono | ضريبة الكربون | taxe carbone |
| emissions trading system (ETS) | sistema de comercio de emisiones (SCE) | نظام تداول الانبعاثات | système d'échange de quotas d'émission (SEQE) |
| mitigation | mitigación | التخفيف | atténuation |
| adaptation | adaptación | التكيّف | adaptation |
| energy transition | transición energética | تحول الطاقة | transition énergétique |

Numbers use Western digits (0–9). Arabic uses its own punctuation (، ؛ ؟) and
«» quotes; Spanish uses “” quotes and opening ¿ ¡;
French uses « » quotes with non-breaking spaces before : ; ? ! and inside « ».
