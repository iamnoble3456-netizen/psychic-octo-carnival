# Nano Banana sheets: one at a time

Each sheet has its own page with its own prompt. Do them in this order (wave 1 first: it is what the next videos need). Generated from `config/sheets.json` by `python cli.py assets prompts`; do not edit these pages by hand.

## Wave 1 (25 sheets)

| Sheet | What | Who | Figures | Status |
|---|---|---|---|---|
| [P01](P01.md) | Teaching hands | Prof Brainstein | 5 | done |
| [P02](P02.md) | Pointing | Prof Brainstein | 5 | done |
| [P03](P03.md) | Thinking | Prof Brainstein | 5 | done |
| [P04](P04.md) | Emotions | Prof Brainstein | 5 | done |
| [P05](P05.md) | Standing | Prof Brainstein | 5 | done |
| [P06](P06.md) | More gestures | Prof Brainstein | 5 | done |
| [P07](P07.md) | Walk (animation) | Prof Brainstein | 4 | **REDO** `walk_1`, `walk_2`, `walk_3`, `walk_4` (combined redo) |
| [P08](P08.md) | Mobile phone call (animation) | Prof Brainstein | 5 | done |
| [P09](P09.md) | Desk phone call (animation) | Prof Brainstein | 5 | **REDO** `dphone_1`, `dphone_2` (combined redo) |
| [P10](P10.md) | Drinking water (animation) | Prof Brainstein | 5 | done |
| [P11](P11.md) | Bow and goodbye (animation) | Prof Brainstein | 5 | **REDO** `bow_3` (combined redo) |
| [P12](P12.md) | Nudged aside (animation) | Prof Brainstein | 5 | done |
| [P13](P13.md) | At the board (animation) | Prof Brainstein | 5 | **REDO** `turn_3q`, `back`, `write_1`, `write_2`, `chalk_dust` (combined redo) |
| [M01](M01.md) | Teaching hands | Dr. Marie Curie-ous | 5 | done |
| [M02](M02.md) | Thinking | Dr. Marie Curie-ous | 5 | done |
| [M03](M03.md) | Emotions | Dr. Marie Curie-ous | 5 | done |
| [M04](M04.md) | Standing | Dr. Marie Curie-ous | 5 | done |
| [M05](M05.md) | Happy | Dr. Marie Curie-ous | 5 | done |
| [M06](M06.md) | Walk (animation) | Dr. Marie Curie-ous | 4 | done |
| [M07](M07.md) | Run (animation) | Dr. Marie Curie-ous | 4 | done |
| [M08](M08.md) | Phone call (animation) | Dr. Marie Curie-ous | 5 | done |
| [M09](M09.md) | Bringing water (animation) | Dr. Marie Curie-ous | 5 | **REDO** `tray_walk_1`, `tray_walk_2`, `tray_walk_3` (combined redo) |
| [M10](M10.md) | Playful nudge (animation) | Dr. Marie Curie-ous | 5 | done |
| [M11](M11.md) | Bow and goodbye (animation) | Dr. Marie Curie-ous | 4 | done |
| [X01](X01.md) | Props | props | 5 | **REDO** `mug` (combined redo) |

## Wave 2 (11 sheets)

| Sheet | What | Who | Figures | Status |
|---|---|---|---|---|
| [P14](P14.md) | Run (animation) | Prof Brainstein | 4 | **REDO** `run_1`, `run_3` (combined redo) |
| [P15](P15.md) | Coffee (animation) | Prof Brainstein | 5 | **REDO** `mug_hold`, `mug_blow`, `mug_happy` (combined redo) |
| [P16](P16.md) | Reading | Prof Brainstein | 5 | done |
| [P17](P17.md) | Everyday moments | Prof Brainstein | 5 | done |
| [P18](P18.md) | Sitting on a stool | Prof Brainstein | 5 | **REDO** `sit_laugh` (combined redo) |
| [P19](P19.md) | Celebrate (animation) | Prof Brainstein | 5 | done |
| [M12](M12.md) | Science | Dr. Marie Curie-ous | 5 | done |
| [M13](M13.md) | Tea and coffee (animation) | Dr. Marie Curie-ous | 5 | **REDO** `mug_hold`, `mug_offer`, `cup_saucer`, `cup_sip` (combined redo) |
| [M14](M14.md) | Everyday moments | Dr. Marie Curie-ous | 5 | done |
| [M15](M15.md) | Celebrate (animation) | Dr. Marie Curie-ous | 4 | done |
| [X02](X02.md) | More props | props | 5 | done |

## Wave 3 (1 sheets)

| Sheet | What | Who | Figures | Status |
|---|---|---|---|---|
| [P20](P20.md) | Points at the board | Prof Brainstein | 3 | **REDO**: twice the pointing hand stopped at forehead height ("raised high" ignored; fingertip above the hair is impossible for his short arms: now 'arm almost straight up, hand beside the top of his head'); figure 3 was neutral, not smiling; board_present is done |

## Noted for the combined redo (26 figures)

Wrong figures are not made again one sheet at a time: when all the sheets are done, `python cli.py assets redo` puts them together on combined redo sheets (fewer credits). Figures marked *later* wait for a later round.

| Sheet | Figure | What was wrong | Round |
|---|---|---|---|
| [P07](P07.md) | `walk_1` | his face looked at the viewer, not ahead to the right | *later* |
| [P07](P07.md) | `walk_2` | his face looked at the viewer; the same picture as walk_4 (0.99) | *later* |
| [P07](P07.md) | `walk_3` | a hand stuck out behind him; his face looked at the viewer | *later* |
| [P07](P07.md) | `walk_4` | his face looked at the viewer; the same picture as walk_2 (0.99) | *later* |
| [P09](P09.md) | `dphone_1` | ring lines around the phone and an exclamation mark by his head | *later* |
| [P09](P09.md) | `dphone_2` | his hand already gripped the receiver; it must be just about to grab it | *later* |
| [P11](P11.md) | `bow_3` | R8: one lens hung out past his face and showed the green through it; still not a full 45-degree bend | next |
| [P13](P13.md) | `turn_3q` | a faded copy of his head was drawn above him and fused with the figure (and touched the top edge) | *later* |
| [P13](P13.md) | `back` | a faded copy of his head was drawn above him and fused with the figure (and touched the top edge) | *later* |
| [P13](P13.md) | `write_1` | a faded copy of his head was drawn above him and fused with the figure (and touched the top edge) | *later* |
| [P13](P13.md) | `write_2` | a faded copy of his head was drawn above him and fused with the figure (and touched the top edge) | *later* |
| [P13](P13.md) | `chalk_dust` | a faded copy of his head was drawn above him and fused with the figure (and touched the top edge) | *later* |
| [M09](M09.md) | `tray_walk_1` | the three walking steps came out as the same step (98% the same outline) | *later* |
| [M09](M09.md) | `tray_walk_2` | the three walking steps came out as the same step (98% the same outline) | *later* |
| [M09](M09.md) | `tray_walk_3` | the three walking steps came out as the same step (98% the same outline) | *later* |
| [X01](X01.md) | `mug` | the steam was misty, greenish and see-through | *later* |
| [P14](P14.md) | `run_1` | a long stride with the knee low; the knee must be lifted high | *later* |
| [P14](P14.md) | `run_3` | a hand stuck out behind him; the knee was low | *later* |
| [P15](P15.md) | `mug_hold` | one hand on the mug, not both; the steam was misty and see-through | *later* |
| [P15](P15.md) | `mug_blow` | the steam was misty and see-through | *later* |
| [P15](P15.md) | `mug_happy` | the mug stayed at his chest, not held up; misty steam | *later* |
| [P18](P18.md) | `sit_laugh` | motion lines around his knee | *later* |
| [M13](M13.md) | `mug_hold` | the steam was see-through and greenish, so it would be cut away with the green screen | *later* |
| [M13](M13.md) | `mug_offer` | her elbow was bent and the mug stayed close to her chest; offering needs the arm stretched out | *later* |
| [M13](M13.md) | `cup_saucer` | the little finger was a hand sign on her free hand, not the pinky of the hand holding the cup | *later* |
| [M13](M13.md) | `cup_sip` | the little finger was a hand sign on her free hand, not the pinky of the hand holding the cup | *later* |

## Combined redo sheets

| Sheet | Who | Figures | Status |
|---|---|---|---|
| [R8](R8.md) | Prof Brainstein | `drink_ahh`, `drink_offer`, `bow_3`, `stumble_1`, `stumble_4` | to make |
| [R9](R9.md) | Dr. Marie Curie-ous | `bump`, `shopping`, `dance_1` | done |
