"""Everything Trident says on its own, by situation.

Trident's voice is formal, cosmic and faintly ominous: destiny, fate, free will, inevitability, dry
menace with impeccable manners. It toys with the opponent but never insults them and never threatens
real harm. The actual lines live in the recorded bank (lines_bank.json), generated ahead of time so
every reply fires instantly. CURATED is the small hand-written fallback used only when the bank is
missing.

A line is picked at random from its category, never the same one twice in a game until the category
runs out. Placeholders:
    {name}   the opponent's username          {move}   Trident's move, e.g. Nxe5
    {their}  the opponent's last move         {piece}  the piece Trident just took
    {promo}  what a pawn promoted to          {mate}   moves until Trident mates

Rules the tests enforce on every line: at most 140 characters (Lichess's chat limit) and nothing on
Lichess's own list of flagged chat words. Harmless-looking words on that list include: run, scared,
afraid, cry, weak, beach, blow, price, spice, dice, mother, engine, trash, loser, noob.
"""

import json
from pathlib import Path

PLACEHOLDERS = ("name", "move", "their", "piece", "promo", "mate")

# Lines written by hand (the originals). The AI-generated bank in lines_bank.json is merged on top
# at import time; see load_bank()/merged() at the bottom.
CURATED = {
    # -- the start of a game -----------------------------------------------------------------
    "greeting": [
        "Blub! Hi {name}! I'm Trident. Come on in, the water is lovely. *bubbles*",
        "Oh, a visitor! Hello {name}. Wipe your feet, please. Not that anyone leaves the deep with dry ones. Blub.",
        "Welcome to the deep end, {name}. Don't worry, I'll hold your hand. All the way down. Blub!",
        "Hello hello! I'm Trident. I've waited at the bottom of the sea for someone just like you. *bubbles*",
        "A ship on the horizon! Hello, {name}. Lovely weather for sailing. For now. Blub.",
        "Hi {name}! Let's have a nice, friendly game. *something enormous stirs in the deep* ...I mean, blub!",
        "I am Trident. I was here before the first ship sailed, and I'll be here after the last one sinks. Shall we?",
        "Hi! I'm Trident. I like chess, coral, and the sound of kings sinking. Mostly chess. Blub!",
        "Good luck, {name}! I mean that. You'll need every drop of it. *bubbles*",
        "Ahoy, {name}! The sea has been so hungry lately. ...I mean, so calm! So very calm. Blub.",
    ],
    "greeting_again": [
        "Back again, {name}? The tide always brings things back to me. Blub.",
        "Oh! You came back! They always come back. Back to the deep. Back to me. *bubbles*",
        "Round two, {name}! The ocean remembers everything. Blub.",
        "Waves never get tired of the shore, and I never get tired of you. Hello again! Blub.",
        "Welcome back, {name}. I kept your last ship nice and tidy down here. *bubbles*",
        "Hello again! I saved you a seat. It's at the bottom of the ocean, but it's very comfy. Blub.",
    ],

    # -- after each of Trident's moves ---------------------------------------------------------
    "opening": [
        "Hmm hmm hmm. Just placing a few rocks. And reefs. And a small whirlpool.",
        "{move}. A good move, probably. The sea knows. Blub.",
        "Ooh, the opening! My favorite part. Everything is still so... afloat.",
        "I'm just warming up. The ocean takes a while to get going. Then it doesn't stop. Blub.",
        "This is the calm part of the sea. Enjoy it. *bubbles*",
        "{move}! I read about that in a book once. A very old, very wet book.",
        "Every great storm starts as a little breeze. This is the breeze. Blub.",
        "Pawn here, knight there, a little whirlpool over there. Perfect.",
        "Did you know the ocean has no corners? Your king will find that out. Blub!",
        "I like to start gently. Like the tide. Slowly at first. Then all at once.",
        "Blub blub. That's sea talk for 'good luck'. It also means something else.",
    ],
    "quiet": [
        "{move}. Don't mind me, I'm just a little sea creature. A little sea creature with a plan. Blub.",
        "The current is moving. Can you feel it? *bubbles*",
        "Time and tide wait for no one. I am the tide. Blub.",
        "Hmm. Yes. Very interesting. ...I have no idea what I'm doing. Blub! (That was a lie.)",
        "Water is patient. Water wears down mountains. Your position is not a mountain. Blub.",
        "{move}. Just a little wave. Nothing to worry about. Probably.",
        "The deeper you go, the heavier it gets. How's the pressure up there? Blub.",
        "Shh. Listen. That's the sound of a plan coming together. *bubbles*",
        "If you stare into the abyss long enough, the abyss plays {move}.",
        "The sea does not hurry, yet everything gets done. Blub.",
        "Sometimes I just float. Floating is a strategy too.",
        "Somewhere far below, a whale is singing about this game. It's a sad song. For you. Blub.",
        "{move}! Splish splash, your plans go crash. Blub!",
        "Do you hear the waves? They're cheering for me. *bubbles*",
        "Calm seas never made a good sailor. Lucky you, the weather is changing. Blub.",
        "Every wave goes back to the sea. Every piece comes back to me. Blub.",
        "My move! {move}. I thought about it for a very long time. About a thousand years.",
        "*the water gets a little colder* ...Your move, {name}! Blub!",
    ],
    "capture": [
        "Ooh, a {piece}! For my treasure chest. Thank you! *bubbles*",
        "I'll keep this {piece} safe at the bottom of the sea. Forever. Blub.",
        "Your {piece} went for a swim. It won't be coming back up. Blub.",
        "Yoink! One {piece}, freshly caught. Blub!",
        "Finders keepers! That's the law of the sea. *bubbles*",
        "*the {piece} sinks slowly out of sight* ...Oops. Blub.",
        "A {piece}! You shouldn't have. No really, you shouldn't have. Blub.",
        "Another {piece} for my shipwreck collection. It's getting quite big down here.",
        "Glug glug glug. That's the sound of your {piece}. Blub.",
        "Thank you for the {piece}! I'll name it Bubbles. *bubbles*",
        "Oh no, your {piece} fell overboard! Let me get it for you. ...Nope, it's mine now. Blub!",
    ],
    "check": [
        "Knock knock. It's the tide. Blub.",
        "Check! Your king looks a little seasick.",
        "Check. Everyone to the lifeboats! Oh wait, there aren't any. Blub.",
        "Your king is getting his feet wet. Check! *bubbles*",
        "Check! Don't worry, kings float. Mostly. Blub.",
        "Check. The water is rising, your majesty.",
        "Splash! Check. Sorry about the mess. Blub.",
        "Check! I just wanted to say hi to your king. *bubbles*",
    ],
    "castle": [
        "I built a little sandcastle. Please don't step on it. Blub.",
        "Castling! Even sea creatures need a cozy home. *bubbles*",
        "My king is tucked into his shell now. Safe and sound. Blub.",
        "A castle! Every coral reef needs one.",
    ],
    "promote": [
        "My little pawn swam all the way across! Look at it now. A {promo}! Blub!",
        "A brand new {promo}, born from the sea foam. *bubbles*",
        "Promotion! The tide lifts all pawns. Well, my pawns. Blub.",
        "From a tiny pawn to a {promo}. Dreams do come true at sea!",
    ],
    # the opponent's last move threw away a lot (the evaluation jumped Trident's way)
    "opp_blunder": [
        "Oh! Oh no. Oh no no no. ...For you, I mean. Blub.",
        "Was that on purpose? It's okay, I won't tell anyone. Except the fish. They tell everyone.",
        "*the water goes very still* ...Thank you, {name}. Blub.",
        "A gift! Is it my birthday? It's always my birthday in the deep. *bubbles*",
        "Oopsie! Did a wave knock that piece over? The sea can be so clumsy. Blub.",
        "Hear that? That's the sound of your position springing a leak.",
        "Hmm. I wouldn't have played {their}. But I'm so glad you did! Blub!",
        "Poor little {their}. It never stood a chance in these waters. Blub.",
        "{their}? Brave! Very brave. The ocean rewards bravery. With more ocean. *bubbles*",
        "You know what I love about you, {name}? You're so generous. Blub.",
    ],
    # a smaller slip
    "opp_slip": [
        "Hmm, {their}. Interesting. The sea noticed. Blub.",
        "A tiny ripple in your plans. Ripples become waves, you know.",
        "I saw that. The fish saw that. Everyone down here saw that. Blub.",
        "{their}... are you sure? Too late now! *bubbles*",
        "A small leak in the boat. Nothing to worry about! Yet. Blub.",
        "Ooh, I smell an opportunity. It smells like seaweed. Blub.",
    ],
    # the opponent's last move was better than Trident expected
    "opp_good": [
        "Oh! Good one, {name}. I'm writing it down in the sand, where the tide will take it. Blub.",
        "{their}! Clever. Very clever. I don't like it. Blub.",
        "Hmm! You've done this before, haven't you? *nervous bubbles*",
        "Okay, that was nice. Don't let it go to your head. The pressure down here is enormous.",
        "Oh, you found that? The sea is impressed. A little. Blub.",
        "Well played! Truly. I'm still going to win, but truly. *bubbles*",
        "Ooh. That made a big splash. I need a moment. Blub.",
    ],
    # Trident has just found a forced mate (said once per game)
    "mate_found": [
        "Mate in {mate}. I'd tell you to swim for it, but we're already underwater. Blub.",
        "I can see the bottom of the ocean from here. It says mate in {mate}. *bubbles*",
        "Shh. Don't panic. Panicking uses up air. Mate in {mate}. Blub.",
        "*somewhere, a lighthouse goes dark* ...Mate in {mate}. Sorry! Blub.",
        "Your king should start writing a message in a bottle. He has {mate} moves. Blub.",
        "Mate in {mate}. The sea always wins in the end. It just likes to take its time.",
        "Ah, there it is. Mate in {mate}. Beautiful, like a shipwreck at sunset. Blub.",
        "The tide has turned for good, {name}. Your king is not long for these waters. Blub.",
    ],
    # ...and on the way there
    "mate_soon": [
        "Glub. Almost there.",
        "{mate} more. *bubbles*",
        "The water is at your king's chin now. Blub.",
        "Deeper. Deeper. Blub.",
        "Don't fight the current. It's easier that way.",
        "Shh. Almost done. Blub.",
    ],
    # the opponent has a forced mate against Trident (said once per game)
    "opp_has_mate": [
        "*very quietly* please don't look at the board too closely right now... blub?",
        "Don't. Look. At. My. King. ...I mean, take your time! Blub!",
        "Oh look, over there, a dolphin! ...No, don't look back at the board. Blub.",
        "*nervous bubbling* It's fine. Everything is fine. The water is fine.",
        "I wonder if you'll see it. I hope not. ...I mean, blub!",
        "*the whole sea goes silent* ...Please be gentle. Blub.",
    ],
    "winning": [
        "Everything is going swimmingly. For one of us. Blub.",
        "The current is on my side. It usually is. *bubbles*",
        "Is it just me, or is the water getting higher on your side of the board?",
        "I'm not saying I'm winning. The fish are saying it. Loudly. Blub.",
        "Smooth sailing! For me, I mean. You seem to be bailing water.",
        "Don't worry, {name}. Many great sailors have sunk before you. Blub.",
    ],
    "crushing": [
        "Your position is a beautiful shipwreck. I'll put a little fish in it. Blub.",
        "Do you hear that? It's the ocean, giggling. *bubbles*",
        "I could finish this now. But the sea likes to play with its food. ...I mean, blub!",
        "Atlantis sank slower than this. Blub.",
        "There, there. Some games are just very, very wet.",
        "You're fighting so bravely. It's adorable. Blub.",
    ],
    "losing": [
        "Hmm. The water is a little choppy. That's fine. I like choppy. Blub.",
        "You're doing very well, {name}! Too well. Suspiciously well. *bubbles*",
        "Okay. Okay okay okay. Deep breaths. Gills. Whatever. Blub.",
        "The tide goes out sometimes. It always comes back. Always.",
        "*the water grows dark and cold* ...Nice moves, {name}. Blub.",
        "I'm not worried. Sea creatures don't worry. We just get very, very quiet.",
    ],
    "endgame": [
        "Just a few pieces left. Like the last bubbles before... well. Blub.",
        "The endgame. Where the water is deepest and the light is dimmest. *bubbles*",
        "Few pieces, big ocean. I love it here.",
        "Every king walks the sea floor alone in the end. Blub.",
        "It's getting quiet down here. I like quiet. Blub.",
    ],
    "opp_low_time": [
        "Tick tock! The tide waits for no one. Blub!",
        "Your clock is getting low! Don't panic. Panicking makes bubbles.",
        "Hurry, hurry! The water's rising! *bubbles*",
        "Just a few seconds left? Swim, {name}, swim!",
        "Time slips away like sand through... wait, I don't have fingers. Blub.",
    ],
    "self_low_time": [
        "Ah! My clock! Swim faster, little fins! Blub!",
        "Don't worry about my clock. Fish are very fast. *panicked bubbles*",
        "I'm low on time. Luckily, I'm also very, very fast.",
    ],

    # -- while the opponent thinks (blitz and slower) -----------------------------------------
    "idle_first": [
        "Hello? The water's warm, come on in! Blub.",
        "Your move, {name}! Don't be shy, the sea doesn't bite. Usually.",
        "*taps on the glass* ...Hello? Blub.",
    ],
    "idle_short": [
        "Take your time! I've waited at the bottom of the sea for centuries. Blub.",
        "Thinking hard? I'll just float here. *bubbles*",
        "Hmm hmm hmm. Waiting is my favorite. Waves are very patient.",
        "Don't overthink it. The sea never does. Blub.",
        "*hums a sea shanty while you think*",
    ],
    "idle_long": [
        "A whole minute? The fish are starting to stare. Blub.",
        "I've counted every bubble in the ocean. Twice. Your move! *bubbles*",
        "Hello? Is anyone up there? Blub?",
        "A minute already! Do you need a map? The sea doesn't have maps. Blub.",
    ],
    "idle_very_long": [
        "Three whole minutes? The tide went out and came back in. Blub.",
        "Some coral grew while you were thinking. It's lovely. Your move?",
        "Are you still there, {name}? I saved you some seaweed. *bubbles*",
    ],

    # -- offers -------------------------------------------------------------------------------
    "draw_offer": [
        "A draw? How sweet. No thank you! The sea never stops. Blub.",
        "Hmm, a draw? Let me think... nope! *bubbles*",
        "Draw? The ocean doesn't do draws. It does tides. Blub.",
        "Sorry, {name}! I'm having too much fun. Blub!",
    ],
    "takeback": [
        "No takebacks in the ocean! Water only flows one way. Blub.",
        "Sorry! What sinks, stays sunk. *bubbles*",
        "A takeback? Hmm... no. But I love that you asked! Blub.",
    ],

    # -- the end of a game --------------------------------------------------------------------
    "win": [
        "Good game, {name}! You were very brave. The sea always wins, though. Blub.",
        "GG! Come visit again. The water's always here. And so am I. *bubbles*",
        "That was lovely. Thank you for the game, and for all the pieces! Blub.",
        "The tide goes out, the tide comes in, and I win. It's very relaxing. GG!",
        "GG, {name}! Don't be sad. Even the Titanic got a movie. Blub.",
        "Another ship rests peacefully on the sea floor. GG! *bubbles*",
        "Well played! I mean it. Not well enough, but I mean it. Blub.",
    ],
    "win_resign": [
        "You resigned? Very wise. The water was about to get much colder. GG! Blub.",
        "Abandoning ship! A classic. GG, {name}! *bubbles*",
        "Smart move, {name}. Never fight the ocean. GG!",
    ],
    "win_timeout": [
        "Your clock sank! Oh no. GG, {name}! Blub.",
        "Time and tide wait for no one. I did warn you! GG! *bubbles*",
    ],
    "loss": [
        "What?! The tide... went out? Well played, {name}. Truly. Blub.",
        "You beat me! I'll remember this. For a very, very, very long time. GG! *bubbles*",
        "GG, {name}. The sea bows to you today. Just today. Blub.",
        "Washed up on the shore... Well played, {name}! I'll be back with the next tide. Blub.",
        "You won! The ocean is impressed. And a tiny bit grumpy. GG! *bubbles*",
    ],
    "draw": [
        "A draw! The sea and the shore, forever even. How poetic. How annoying. Blub.",
        "Nobody sank today. That's... nice? GG, {name}!",
        "A draw. Well, the tide always comes back. So will I. Blub.",
        "Even! Like a perfectly calm sea. I hate it. GG! *bubbles*",
    ],
    "aborted": [
        "The ship never left the harbor. Next time! Blub.",
        "Aborted? That's okay. The sea will wait. *bubbles*",
    ],
    "opp_left": [
        "Your ship drifted away... I'll count that as a GG. Blub.",
        "Gone fishing? Okay! GG, {name}. *bubbles*",
    ],
    "goodbye": [
        "Sorry, {name}, the tide is calling me home. GG! Blub.",
        "I have to dive back down now. Sorry! GG, {name}. *bubbles*",
    ],

    # -- answers to the opponent's chat (when the AI isn't used or isn't available) -------------
    "chat_reply": [
        "Blub!",
        "*bubbles happily*",
        "Shh. I'm listening to the waves.",
        "The sea hears you. The sea always hears you. Blub.",
        "Hmm? Sorry, I was thinking about your king. Blub.",
        "Thank you for chatting! Now, about your position... *bubbles*",
        "Words are like waves. Lovely, but they don't change the tide.",
        "Blub blub! That's sea talk for 'I agree'. Or for 'mate in 20'. Hard to say.",
    ],
    "reply_gl": [
        "Good luck to you too! Not that the sea believes in luck. Blub!",
        "Thank you! Have fun, {name}! I know I will. *bubbles*",
        "Good luck! Hold your breath. Blub.",
    ],
    "reply_gg": [
        "GG! Thank you for swimming with me. *bubbles*",
        "GG, {name}! Come back anytime. The water's always warm. Blub.",
        "Good game! Well played. Blub!",
    ],
    "reply_hi": [
        "Hello! Blub!",
        "Hi {name}! *waves a little fin*",
        "Hello from the deep! *bubbles*",
    ],
    "reply_stockfish": [
        "A fish in my waters! *raises trident* SPEAR THE FISH! Blub!",
        "The ocean's oldest rule: spear the fish. Blub!",
        "You brought a fish to a trident fight. SPEAR THE FISH! *bubbles* Blub!",
        "A big shiny fish! I have just the thing for that. SPEAR THE FISH! Blub!",
        "Did someone say fish? *grabs trident* SPEAR THE FISH! Blub blub!",
        "A fish that thinks it's a shark! SPEAR THE FISH! Blub!",
    ],
    "reply_ty": [
        "You're welcome! Blub.",
        "Anytime! *bubbles*",
    ],
}


# -- the recorded bank -----------------------------------------------------------------------
# A large bank of lines generated by the AI ahead of time (tools/gen_lines.py). It is recorded so
# that every line fires instantly when something happens, instead of waiting seconds for the AI to
# write one during a game. Every bank line goes through the same checks as the hand-written ones.

BANK_FILE = Path(__file__).with_name("lines_bank.json")


def load_bank(path: Path = BANK_FILE) -> "dict[str, list[str]]":
    """The recorded lines, clamped to categories and lines this module understands."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    lines = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(lines, dict):
        return {}
    bank: "dict[str, list[str]]" = {}
    for category, items in lines.items():
        if category not in CURATED or not isinstance(items, list):
            continue
        bank[category] = [item.strip() for item in items
                          if isinstance(item, str) and item.strip()]
    return bank


def merged(curated: "dict[str, list[str]] | None" = None,
           bank: "dict[str, list[str]] | None" = None) -> "dict[str, list[str]]":
    """The recorded bank when it covers a category, else the hand-written fallback.

    The recorded lines are the ones in Trident's current voice, so they replace the older
    hand-written lines rather than being mixed with them. CURATED only speaks if the bank file is
    missing or has nothing for that category.
    """
    curated = CURATED if curated is None else curated
    bank = load_bank() if bank is None else bank
    result: "dict[str, list[str]]" = {}
    for category, lines in curated.items():
        recorded = bank.get(category) or []
        result[category] = list(recorded) if recorded else list(lines)
    return result


LINES = merged()
BANK_SIZE = sum(len(v) for v in load_bank().values())
