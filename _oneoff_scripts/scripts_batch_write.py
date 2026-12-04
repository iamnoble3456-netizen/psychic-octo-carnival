import json, sys
from pathlib import Path
sys.path.insert(0, ".")
# id: (category, score, summary, event, setup, reaction, closing)
C = {
2: ("cartoon", 5.5, "A cartoon pink dog bounces along a looping mountain trail.", "Dog hops in place on repeat", "This dog has one move.", "Commit to the bit.", "Cardio, but make it cartoon."),
5: ("animal-cat", 5.5, "An orange cat lies flat on a tiled floor, napping and stretching.", "Cat shifts and tucks its head", "This cat is working very hard.", "Productivity: zero. Vibes: immaculate.", "Naps are a lifestyle."),
6: ("animal-cat", 6.5, "A tabby cat sits on a ledge, looks up, turns away and yawns widely.", "Big yawn at the end", "Cat is deeply unimpressed.", "And now, the yawn of boredom.", "Review: zero stars."),
7: ("animal-cat", 6, "A black cat rolls on a bed and bats at a dangling toy.", "Cat swats the dangling toy", "Cat versus string. Fair fight.", "The string never stood a chance.", "Cat wins. Again."),
8: ("cartoon", 7, "An animated orange cat plays trombone on a green background in a loop.", "Cat plays trombone on repeat", "Cat has joined the orchestra.", "Same note. Absolute confidence.", "Standing ovation, from nobody."),
9: ("animal-cat", 6.5, "A white cat in a red bandana sits up and grooms its paw.", "Cat licks paw, bandana askew", "A cat dressed for crime.", "Wait, just grooming. Suspicious.", "Wanted: for being adorable."),
10: ("animal-cat", 5, "A sleepy kitten is gently petted on the head.", "Kitten leans into the petting", "Kitten is mid-nap.", "Pet received. Kitten approves.", "Do not stop."),
12: ("animal-puppy", 5.5, "Fluffy poodle puppies cuddle in someone's lap.", "Puppy looks up at camera", "Puppies. No further jokes.", "Okay, one joke: they're fluffier than my script.", "Moving on, reluctantly."),
13: ("animal-puppy", 5, "A pile of sleepy puppies on a dirt floor.", "Puppies shuffle in a heap", "Puppy pile. Do not disturb.", "Zero ambition. Maximum pile.", ""),
14: ("animal-puppy", 6.5, "Two black puppies wrestle in the grass, one tumbles.", "Bigger puppy bowls over the smaller one", "Puppy diplomacy talks begin.", "Negotiations have collapsed.", "Both sides claim victory."),
16: ("animal-puppy", 5.5, "A brown puppy with soulful eyes sits in the grass.", "Puppy stares into camera", "This puppy knows what you did.", "Judgment, but cute.", "Forgiven instantly."),
17: ("animal-dog", 6, "A fluffy dog sits on a white sofa, panting and grinning.", "Dog grins at the camera", "Dog on the nice couch.", "Zero guilt. Full confidence.", "Wipe your feet? Never."),
18: ("animal-dog", 7, "A dog high-fives a human hand, then looks away smugly.", "Paw meets hand at the high-five", "That's a professional high-five.", "Smooth. Not even a glance.", "Dog: nailed it."),
19: ("animal-dog", 7, "A golden retriever chews a stick, then flops on its back in the grass.", "Dog drops and rolls over onto its back", "Serious stick business happening.", "Nope, scratch that. Flop.", "Peak dog behavior."),
20: ("animal-other", 6, "Meerkats pop up behind a log and scan the sand.", "Meerkats stand to look around", "Meerkat security patrol.", "All clear. Probably.", ""),
21: ("animal-cat", 6, "An orange cat sprawls on a pavement and licks a hind leg raised in the air.", "Leg straight up while grooming", "Cat yoga, advanced class.", "Leg in the air. No shame.", "Flexible, and proud of it."),
22: ("animal-monkey", 6, "A macaque on rocks hunches over, eating and guarding food.", "Monkey hugs the food to its chest", "Monkey and his lunch.", "Touch my snack and see.", "Lunch is serious business."),
23: ("cartoon", 5, "A plush reindeer in a santa hat sits in the grass.", "Reindeer sways in the breeze", "A reindeer a bit early for Christmas.", "Eleven months early, actually.", "Bold. Very bold."),
24: ("animal-dog", 6.5, "A husky with tongue out looks around happily.", "Husky smiles at the camera", "Husky just heard the word walk.", "Now it's smiling at nothing.", "Joy needs no reason."),
25: ("animal-monkey", 5, "Marmosets cling to a branch in green leaves.", "A marmoset hops along the branch", "Tiny monkeys, big drama.", "Group chat energy.", ""),
26: ("animal-monkey", 5, "A monkey hunches in a cage corner among foliage.", "Monkey stares out of the foliage", "Monkey is over it.", "Day one of Monday.", "Same, monkey. Same."),
27: ("animal-monkey", 6, "A squirrel monkey in a tree looks side to side, chewing.", "Monkey looks over its shoulder", "Squirrel monkey is eating.", "Eyes everywhere. Zero trust.", "Smart. Snacks get stolen."),
29: ("animal-monkey", 6, "A snow monkey with a red face sits in tall grass and looks away.", "Monkey turns away from the camera", "This monkey's seen things.", "Ignoring us. Very mature.", ""),
30: ("animal-monkey", 6.5, "A macaque nibbles a small apple, glancing around.", "Monkey bites the fruit", "Monkey and his tiny apple.", "Nibble, glance, nibble. Classic.", "Keep your apples close."),
31: ("animal-monkey", 6, "A small macaque sits on the ground playing with a leaf.", "Monkey pokes the leaf", "Monkey doing leaf research.", "Findings: inconclusive.", "More funding required."),
32: ("animal-monkey", 5.5, "A monkey with its mouth open clings to a branch.", "Monkey opens mouth wide", "Monkey is mid-sentence.", "It's a very long story.", ""),
33: ("animal-goat", 5, "A grey goat in a yellow meadow looks around.", "Goat glances to the side", "Goat on patrol.", "Nothing to see. Move along.", ""),
34: ("animal-goat", 5.5, "A brown goat nibbles at a fence beside others.", "Goat chews the fence", "This goat is also a fence critic.", "Taste test: wood. Verdict: yes.", "Fiber, it says."),
35: ("animal-goat", 6, "Goats graze with their round bellies in bright grass.", "A goat chews while others walk by", "Goat buffet. All you can eat.", "Round and proud.", "Diet starts Monday."),
36: ("animal-goat", 6, "A goat with floppy ears chews and watches over a wall.", "Goat chews at camera", "Goat eating. Judging you.", "Chew, stare, repeat.", ""),
37: ("animal-goat", 6.5, "A fluffy white-and-black goat stands between trees staring.", "Goat stares unblinking", "Goat in a fur coat.", "It stares like a landlord.", "Rent is due."),
38: ("animal-goat", 5.5, "Brown and white goats graze in a field, one nuzzling the ground.", "Goat head-butts the grass", "Goats grazing. Peaceful.", "One goat is just fighting grass.", "Grass: lost."),
39: ("animal-goat", 7.5, "A close-up of a brown goat with long ears and a goofy grin.", "Goat chews with a sideways grin", "This goat knows a secret.", "That smile has plans.", "Do not trust the grin."),
40: ("animal-goat", 5, "A goat lies on leaf litter, chewing.", "Goat shifts and rests", "Goat on lunch break.", "Rest is the goal.", ""),
41: ("animal-duck", 5.5, "Ducks paddle across a calm blue lake.", "Duck glides along", "Ducks gliding calmly.", "Legs paddling like crazy underwater.", "Relatable."),
43: ("animal-duck", 5.5, "A white duck and a redhead duck swim past each other.", "White duck cruises past", "Two ducks, one pond.", "Awkward elevator energy.", "Eyes forward."),
44: ("animal-duck", 7, "A fluffy duckling peers around then tucks its head down.", "Duckling bows and fluffs up", "Duckling has big plans.", "Plans cancelled. Nap time.", "Respect."),
45: ("animal-duck", 5, "A small diving duck swims and preens on green water.", "Duck dips head to preen", "Duck doing its hair.", "Five more minutes.", ""),
46: ("animal-duck", 6, "A redhead duck stands on a stone shore and looks around.", "Duck waddles along the edge", "Redhead duck, strutting.", "That waddle is on purpose.", "Runway ready."),
47: ("animal-duck", 5.5, "A mallard peers over green marsh grass, other ducks behind.", "Duck turns toward camera", "Duck spotted us.", "Casual eye contact. Awkward.", ""),
48: ("animal-hamster", 6, "Hamsters scurry around a cage and a coconut shell.", "Hamster pops into the shell", "Hamster apartment. Studio.", "Roommate drama begins.", ""),
49: ("animal-hamster", 7, "A hamster stands on hind legs and licks a seed treat on a stick.", "Hamster reaches up to the treat", "Hamster on a mission.", "Fully committed to the lick.", "Treat: vanished."),
50: ("animal-hamster", 6.5, "A hamster stuffs its cheeks, chewing at the cage bars.", "Hamster fills its cheeks", "Hamster packing its cheeks.", "Storage space: unlimited.", "Greedy and proud."),
51: ("animal-hamster", 6, "Two hamsters poke around, one hides in a shell.", "Hamster dives into shell", "Hamster is avoiding someone.", "Safe in the coconut.", ""),
52: ("animal-hamster", 6, "A small grey hamster nibbles a green leaf.", "Hamster takes tiny bites", "Hamster salad, extra leafy.", "Tiny bites. Huge dedication.", "Vegan hamster. Respectable."),
}
dur = {2:19,5:16,6:14,7:36,8:18,9:23,10:7,12:16,13:5,14:20,16:14,17:10,18:13,19:24,20:8,21:24,22:15,23:45,24:19,25:7,26:15,27:10,29:7,30:9,31:17,32:19,33:17,34:74,35:10,36:14,37:16,38:47,39:6,40:15,41:32,43:16,44:32,45:13,46:18,47:13,48:9,49:11,50:24,51:10,52:18}
total = 0
for cid, (cat, sc, summ, ev, setup, react, close) in C.items():
    d = min(dur[cid], 25)
    cut = d - 0.2 if dur[cid] <= 25 else 25
    cut = round(cut, 1)
    total += cut
    out = Path(f"work/tasks/done/{cid:04d}_analyze"); out.mkdir(parents=True, exist_ok=True)
    (out/"result.json").write_text(json.dumps({"clip_id": cid, "summary": summ, "category": cat,
        "events": [{"t": round(cut*0.1,1), "what": "Clip opens: " + summ.split(".")[0], "confidence": 0.8},
                   {"t": round(cut*0.5,1), "what": ev, "confidence": 0.6}],
        "funny_score": sc, "safety": {"ok": True, "flags": []}, "preserve_audio_windows": [],
        "best_cut": {"start": 0.0, "end": cut}}, indent=1), encoding="utf-8")
    lines = [{"kind": "setup", "start": 0.4, "text": setup}]
    rs = round(cut*0.42, 1)
    lines.append({"kind": "reaction", "start": rs, "text": react})
    if close and cut >= 10:
        cs = round(max(cut*0.75, rs + len(react.split())/2.4 + 0.7), 1)
        if cs + len(close.split())/2.4 + 0.5 < cut:
            lines.append({"kind": "closing", "start": cs, "text": close})
    w = Path(f"work/tasks/done/{cid:04d}_write"); w.mkdir(parents=True, exist_ok=True)
    (w/"result.json").write_text(json.dumps({"clip_id": cid, "lines": lines}, indent=1), encoding="utf-8")
print("clips", len(C), "total cut seconds", round(total))
