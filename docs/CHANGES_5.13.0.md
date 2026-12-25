## In short
The page that connects a phone shows the steps and the code to scan side by side.

## What it was like
"Your phone" was one sentence and a button. The button gave four rows with "Scan" and "Copy link", each with half a sentence of instructions. "Scan" opened a box over the page, which covered the instructions. The private links stayed on the page until someone hid them, also after going to another page.

## Two layouts, one task
The task: "Put NineS on my iPhone." One way is an assistant with a page per step, which hides the steps that come later. The other shows all steps beside the code. The second was chosen: the eyes move between the phone and one page that does not change. The price: the four ways are chosen at the top, so they are no longer all described at once.

## What changed, file by file
- `Settings.qml`: the new page. The box with the code is gone, because the code now stands on the page. Links are forgotten when another page or setting is opened, and after three minutes.

## Checked
- On invented data: each way, show, hide, leave and come back. Dark at 1340 x 880, light at 960 x 580, and 960 x 580 with everything 150 percent large.
- 1 new test: the links are forgotten.
- 1097 passed.

## Iteration log entry
- Goal: a phone is connected without looking anything up.
- Look upgrade: steps and code on one calm page.
- Ease-of-use upgrade: no box over the instructions, and private codes hide by themselves.
- Tests: 1097 passed.
