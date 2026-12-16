"""Two interchangeable setups and two payoffs per father-and-son premise."""

STORIES = {
    "hype": (
        (
            "chorus_workout",
            (
                (
                    ("squat", "double_take", "SON", "MORE SQUATS?!", "stern", "startled"),
                    ("nod", "tap", "DAD", "TILL THE SONG ENDS.", "smug", "smug"),
                ),
                (
                    ("squat", "lean_in", "SON", "WHEN DO WE REST?", "stern", "nervous"),
                    ("scold", "tap", "DAD", "AFTER THIS SONG.", "smug", "smug"),
                ),
            ),
            (
                (
                    ("squat", "tap", "SON", "I PUT IT ON REPEAT.", "happy", "smug"),
                    ("freeze", "laugh", "DAD", "CALL MY KNEES A CAB.", "shocked", "laughing"),
                ),
                (
                    ("squat", "double_take", "SON", "IT'S THE ONE-HOUR MIX.", "worried", "startled"),
                    ("wave", "laugh", "DAD", "GOODBYE, LEGS.", "worried", "laughing"),
                ),
            ),
        ),
        (
            "dance_battle_judge",
            (
                (
                    ("arms_crossed", "bounce", "SON", "DANCE BATTLE?", "skeptical", "smug"),
                    ("wink", "nod", "DAD", "YOU GO FIRST.", "wink", "bliss"),
                ),
                (
                    ("arms_crossed", "sway", "SON", "BEAT THIS, DAD!", "skeptical", "smug"),
                    ("salute", "headbang", "DAD", "CHALLENGE ON.", "smug", "bliss"),
                ),
            ),
            (
                (
                    ("bhangra", "shock", "DAD", "YOUR TURN AGAIN.", "excited", "startled"),
                    ("shuffle", "film", "SON", "I'M THE CAMERAMAN NOW.", "happy", "deadpan"),
                ),
                (
                    ("kick", "duck", "SON", "THAT'S A FOUL!", "smug", "startled"),
                    ("salute", "recoil", "DAD", "I'M ALSO THE REF.", "wink", "angry"),
                ),
            ),
        ),
        (
            "human_alarm",
            (
                (
                    ("idle", "peek", "SON", "DAD, IT'S NOON!", "sleepy", "startled"),
                    ("shake_head", "tap", "DAD", "FIVE MORE MINS.", "sleepy", "smug"),
                ),
                (
                    ("nod", "lean_in", "SON", "WAS THAT A SNORE?", "sleepy", "deadpan"),
                    ("shrug", "tap", "DAD", "RESTING MY EYES.", "sleepy", "smug"),
                ),
            ),
            (
                (
                    ("disco", "double_take", "DAD", "MY SONG!", "excited", "startled"),
                    ("bhangra", "text", "SON", "NEW ALARM SAVED.", "happy", "smug"),
                ),
                (
                    ("robot", "recoil", "SON", "YOU'RE UP!", "sleepy", "startled"),
                    ("shuffle", "laugh", "DAD", "I'M SLEEPWALKING.", "sleepy", "laughing"),
                ),
            ),
        ),
    ),
    "party": (
        (
            "wedding_rehearsal",
            (
                (
                    ("think", "bounce", "SON", "WEDDING SOLO, DAD?", "neutral", "curious"),
                    ("scold", "nod", "DAD", "NO SHOWING OFF.", "stern", "deadpan"),
                ),
                (
                    ("listen", "lean_in", "SON", "WEDDING DUET?", "skeptical", "curious"),
                    ("arms_crossed", "shrug", "DAD", "KEEP IT SIMPLE.", "stern", "deadpan"),
                ),
            ),
            (
                (
                    ("bhangra", "double_take", "SON", "THAT'S SIMPLE?", "excited", "startled"),
                    ("kick", "duck", "DAD", "THAT'S MY ENTRANCE.", "smug", "nervous"),
                ),
                (
                    ("disco", "film", "SON", "SAVE SOME FOR THE GROOM!", "happy", "nervous"),
                    ("shuffle", "laugh", "DAD", "HE CAN DANCE BACKUP.", "wink", "laughing"),
                ),
            ),
        ),
        (
            "solo_photobomb",
            (
                (
                    ("salute", "selfie", "SON", "DAD, OUT OF FRAME!", "smug", "stern"),
                    ("nod", "tap", "DAD", "I'LL STAY BACK.", "wink", "bliss"),
                ),
                (
                    ("wave", "selfie", "SON", "JUST ME, OKAY?", "happy", "nervous"),
                    ("salute", "nod", "DAD", "I'M INVISIBLE.", "smug", "bliss"),
                ),
            ),
            (
                (
                    ("disco", "double_take", "SON", "DAD, YOU'RE IN SHOT!", "excited", "angry"),
                    ("freeze", "laugh", "DAD", "I'M A LAMP.", "neutral", "laughing"),
                ),
                (
                    ("robot", "selfie", "SON", "WHAT'S BEHIND ME?", "neutral", "startled"),
                    ("bhangra", "recoil", "DAD", "A LIVE FILTER.", "wink", "deadpan"),
                ),
            ),
        ),
        (
            "freeze_dance_rules",
            (
                (
                    ("clap", "bounce", "SON", "FREEZE DANCE?", "excited", "bliss"),
                    ("shuffle", "tap", "SON", "AND... FREEZE!", "happy", "smug"),
                ),
                (
                    ("disco", "headbang", "DAD", "CAN YOU FREEZE?", "happy", "bliss"),
                    ("bhangra", "nod", "SON", "HOLD THAT POSE!", "excited", "smug"),
                ),
            ),
            (
                (
                    ("freeze", "freeze", "SON", "YOU CAN BLINK, DAD.", "shocked", "deadpan"),
                    ("freeze", "laugh", "DAD", "NICE TRY.", "stern", "laughing"),
                ),
                (
                    ("freeze", "freeze", "DAD", "FIRST TO MOVE LOSES.", "smug", "stern"),
                    ("tap", "glance", "SON", "YOUR FOOT JUST LOST.", "worried", "smug"),
                ),
            ),
        ),
    ),
    "unknown": (
        (
            "dad_knows_the_intro",
            (
                (
                    ("arms_crossed", "tap", "SON", "NEW SONG. GUESS IT!", "skeptical", "smug"),
                    ("listen", "glance", "DAD", "NEW, HUH?", "skeptical", "curious"),
                ),
                (
                    ("think", "tap", "SON", "IT DROPPED TODAY!", "neutral", "smug"),
                    ("listen", "lean_in", "DAD", "THAT INTRO...", "skeptical", "curious"),
                ),
            ),
            (
                (
                    ("shuffle", "double_take", "DAD", "I DANCED TO THIS IN '99.", "happy", "startled"),
                    ("wink", "shock", "SON", "YOU WERE THE TREND?", "smug", "startled"),
                ),
                (
                    ("nod", "glance", "DAD", "THAT WAS MY RINGTONE.", "smug", "nervous"),
                    ("salute", "laugh", "SON", "DID YOU EVER PICK UP?", "wink", "laughing"),
                ),
            ),
        ),
        (
            "song_stuck_on_loop",
            (
                (
                    ("scold", "headbang", "DAD", "THAT SONG AGAIN?", "stern", "bliss"),
                    ("arms_crossed", "tap", "SON", "FINE. PAUSED.", "neutral", "angry"),
                ),
                (
                    ("facepalm", "sway", "DAD", "PAUSE IT. PLEASE.", "worried", "bliss"),
                    ("listen", "tap", "SON", "DONE.", "neutral", "deadpan"),
                ),
            ),
            (
                (
                    ("tap", "glance", "SON", "STILL HEAR IT?", "worried", "curious"),
                    ("shake_head", "laugh", "DAD", "HOW DO I MUTE MY BRAIN?", "shocked", "laughing"),
                ),
                (
                    ("nod", "double_take", "SON", "ARE YOU HUMMING IT?", "happy", "startled"),
                    ("clap", "laugh", "DAD", "I'M THE AD-FREE VERSION.", "smug", "laughing"),
                ),
            ),
        ),
        (
            "last_percent",
            (
                (
                    ("listen", "clutch", "SON", "1% BATTERY!", "worried", "nervous"),
                    ("think", "tap", "SON", "ONE LAST SONG.", "neutral", "bliss"),
                ),
                (
                    ("idle", "double_take", "SON", "PHONE'S DYING!", "shocked", "startled"),
                    ("nod", "clutch", "DAD", "MAKE IT COUNT.", "stern", "nervous"),
                ),
            ),
            (
                (
                    ("robot", "glance", "SON", "WHY SO SLOW?", "neutral", "curious"),
                    ("freeze", "laugh", "DAD", "BATTERY SAVER MODE.", "sleepy", "laughing"),
                ),
                (
                    ("shuffle", "film", "DAD", "YOU'RE FILMING ME?", "shocked", "smug"),
                    ("freeze", "hide", "SON", "GOT TWO WHOLE FRAMES.", "worried", "deadpan"),
                ),
            ),
        ),
    ),
}
