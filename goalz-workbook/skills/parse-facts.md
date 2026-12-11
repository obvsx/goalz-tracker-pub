# Skill: parse a results file into the goal workbook

Skill version: goalz-workbook 1

You turn ONE source file with achieved results (xlsx, pptx or text PDF) into one new **fact
iteration** (F1, F2 …) of an existing goal workbook. The plan must already be in the workbook.
Scripts match nothing for you and calculate everything; your job is to **copy the reported values
and attach each one to the right plan item**.

## What you need from the user (guided, see SKILL.md "Guided intake")

Propose and confirm, never ask open questions or guess:

- the source file path (the one thing the user must give).
- run `python3 <kit>/goalz.py status workbooks --source <source> --facts` and confirm what it read:
  the **product**, the **year / period** the results are for ("The file covers **1 квартал 2026**, so
  Kino 2026, Q1. Right?"), that it is a **results** file, and **preliminary or confirmed**.
- then say the report's `message`: "Kino_2026.xlsx exists (P1, F1); this results file becomes F2."
  `needs_goals_first` → the workbook (or its goals) is missing: ask for the goals file first and
  follow parse-plan.md. `already_imported` → stop, nothing new. `confirm_first` → ask that first
  (e.g. a workbook `Kino_2026.xlsx` exists but the file says `Kyno`).

The workbook `workbooks/<Product>_<Year>.xlsx` must exist and contain a plan; `start --facts` never
creates one.

## The procedure (follow it exactly)

1. Once per session: `python3 <kit>/probe.py`.
2. The intake above: `python3 <kit>/goalz.py status workbooks --source <source> --facts`, confirmed with the user.
3. `python3 <kit>/goalz.py start workbooks/<Product>_<Year>.xlsx <source> --facts`
4. Do exactly what each STEP says and run the `goalz.py submit …` it prints. Fix errors and
   resubmit. `goalz.py next <workbook>` shows the current step again.
5. On `ALL PARTS HANDED IN`: `python3 <kit>/goalz.py finish workbooks/<Product>_<Year>.xlsx`;
   fix the draft lines it names until it says `DONE`.
6. Tell the user: the iteration id, the counts, the findings, the page to open (`goalz.html`, the
   product's tab; this file is `Results F#` in its row), and every fact you skipped.

## Step 1: the [Iterations] row

`type=fact`; `scope` = the reported period (`Q1` … `Q4`, or `FY` for the year); leave `based_on`
empty (the script sets it to the signed plan); `signed` = `no` unless the results file itself is
explicitly approved.

## Steps 2+: the [Facts] rows

The driver gives you `plan_in_force.txt`: the plan items with their IDs, names, units and targets.
For each reported value in the current part:

1. **Find the item**: same `system_id` (when it is a `;`-list of quarter IDs, any one shared ID is a
   match) → else the same name (ignore case, spaces, punctuation) →
   else the same position and unit in the form. If nothing matches, **skip it** and report it at
   the end. Never create items.
2. `period`: the period the value is for.
3. `fact_value`: the number exactly as the cell holds it, in the same scale as the plan target
   (a target of `0.03` with a fact cell `0.021` → `0.021`). Text (`выполнено`, `-`) → `fact_value`
   empty and the text in `fact_text`.
4. `reported_attainment`: only if the file states a percent of plan for the item. A fraction
   `0,95` → `95`. Never compute it.
5. `source` = the reference at the start of the dump line.

## Worked example — admin-form results sheet

```
Avto_facts_Q1.xlsx › Шкала оценки 2026 › 1: A=Наименование ключевого результата (Key result) | B=Ед.им. | C=Вес O | D=Вес KR | E=План | F=Факт/ Прогноз | G=Квартал | H=Год | I=% выполнения (по данным ДЗО) | J=Комментарий
Avto_facts_Q1.xlsx › Шкала оценки 2026 › 2: A=KR1 | B=тыс. шт. | C=0.25 | D=0.15 | E=17 | F=16.2 | G=1 | H=2026 | I=0.95
Avto_facts_Q1.xlsx › Шкала оценки 2026 › 6: A=KR5 | B=млн руб. | D=0.15 | E=1.0069294420411163 | F=0.62 | G=1 | H=2026 | I=0.7 | J=source rounds differently
```

plan_in_force.txt says `G01.KR1 | kr | G01 | | KR1 | тыс. шт. | 0.15 | 17 …` and
`G02.KR2 | kr | G02 | | KR5 | млн руб. | 0.15 | 1.0069294420411163 …`.

```
[Facts]
iteration_id,item_id,period,fact_value,fact_text,reported_attainment,comment,source
F1,G01.KR1,Q1,16.2,16.2,95,,Avto_facts_Q1.xlsx › Шкала оценки 2026 › 2
F1,G02.KR2,Q1,0.62,0.62,70,source rounds differently,Avto_facts_Q1.xlsx › Шкала оценки 2026 › 6
```

Note: `KR5` in the results file is the plan item `G02.KR2` (matched by name, not by number).

## Never do

- compute attainment, totals or grades (the facts page does that)
- create an item that is not in the plan, or change the plan
- convert scales (percent ↔ fraction, тыс. ↔ млн)
- fix a broken source value: write it in `source_problem`
- copy person names (ФИО)
