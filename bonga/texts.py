"""Every label and message. Users see their language; counselor and admin screens are English."""

# action -> (English, Amharic, style). Styles: primary = main action, success, danger, None.
BUTTONS = {
    "find":      ("Find Counselor", "አማካሪ ፈልግ", "primary"),
    "requests":  ("My Requests", "ጥያቄዎቼ", None),
    "end":       ("End Chat", "ውይይት ጨርስ", "danger"),
    "history":   ("History", "ታሪክ", None),
    "topics":    ("My Topics", "ርዕሶቼ", None),
    "report":    ("Report", "ሪፖርት", None),
    "reports":   ("Reports", None, "primary"),
    "help":      ("Help", "እገዛ", None),
    "urgent":    ("Urgent Help", "አስቸኳይ እገዛ", "danger"),
    "back":      ("Back", "ተመለስ", None),
    "done":      ("Done", "ጨርሻለሁ", "primary"),
    "counselees": ("My Counselees", "ተማካሪዎቼ", "primary"),
    "settings":  ("Settings", "ቅንብሮች", None),
    "stats":     ("Statistics", None, None),
    "list":      ("List Counselors", None, None),
    "add":       ("Add Counselor", None, "primary"),
    "remove":    ("Remove Counselor", None, "danger"),
    "reset":     ("Reset User Data", None, "danger"),
    "broadcast": ("Broadcast", None, None),
    "mode":      ("Counselor Mode", None, "success"),
    "close":     ("Close Panel", None, None),
}

USER_MENU = [["find"], ["requests", "end"], ["history", "settings"], ["help", "report"], ["urgent"]]
COUNSELOR_MENU = [["counselees"], ["settings", "history"], ["end", "report"], ["help"]]
ADMIN_MENU = [["stats", "list"], ["add", "remove"], ["reset", "broadcast"], ["reports", "mode"], ["close"]]

MESSAGES = {
    "welcome": ("Welcome to the anonymous counseling service.\nChoose your language.", None),
    "ask_nickname": ("Choose a nickname (2 to 20 letters or numbers). Do not use your real name.",
                     "ቅጽል ስም ይምረጡ (ከ2 እስከ 20 ፊደል ወይም ቁጥር)። እውነተኛ ስምዎን አይጠቀሙ።"),
    "bad_nickname": ("That nickname can't be used. Try another.", "ይህን ቅጽል ስም መጠቀም አይቻልም። ሌላ ይሞክሩ።"),
    "nickname_taken": ("That nickname is taken. Try another.", "ይህ ቅጽል ስም ተይዟል። ሌላ ይሞክሩ።"),
    "ask_sex": ("What is your sex?", "ጾታዎ ምንድን ነው?"),
    "ask_topics": ("Select your topics, then tap Done.", "ርዕሶችን ይምረጡ፣ ከዚያ «ጨርሻለሁ» ይጫኑ።"),
    "need_topic": ("Select at least one topic.", "ቢያንስ አንድ ርዕስ ይምረጡ።"),
    "ready": ("You're set. Tap Find Counselor.\nThe counselor sees only your nickname. The system stores "
              "your Telegram ID and messages.",
              "ተዘጋጅተዋል። «አማካሪ ፈልግ» ይጫኑ።\nአማካሪው የሚያየው ቅጽል ስምዎን ብቻ ነው። ሲስተሙ የቴሌግራም መለያዎን እና መልዕክቶችዎን ያስቀምጣል።"),
    "menu": ("Choose an option.", "አማራጭ ይምረጡ።"),
    "pick": ("Choose a counselor.", "አማካሪ ይምረጡ።"),
    "none": ("No counselor is free for your topics right now. We can tell you when one is.",
             "አሁን ለርዕሶችዎ ነፃ አማካሪ የለም። ሲኖር ልናሳውቅዎ እንችላለን።"),
    "notify_me": ("Notify Me", "አሳውቀኝ"),
    "will_notify": ("We'll message you when a counselor is free.", "አማካሪ ነፃ ሲሆን እናሳውቅዎታለን።"),
    "spot_open": ("A counselor is free now. Tap Find Counselor.", "አሁን ነፃ አማካሪ አለ። «አማካሪ ፈልግ» ይጫኑ።"),
    "spot": ("spot", "ቦታ"),
    "spots": ("spots", "ቦታዎች"),
    "sent": ("Request sent to {name}. You can ask others while you wait.",
             "ጥያቄዎ ለ{name} ተልኳል። እየጠበቁ ሌሎችንም መጠየቅ ይችላሉ።"),
    "duplicate": ("You already asked this counselor.", "ይህን አማካሪ አስቀድመው ጠይቀዋል።"),
    "limit": ("You already have {max} requests waiting. Cancel one in My Requests.",
              "{max} ጥያቄዎች እየጠበቁ ነው። አንዱን «ጥያቄዎቼ» ውስጥ ይሰርዙ።"),
    "unavailable_counselor": ("That counselor is no longer free. Choose another.", "አማካሪው አሁን ነፃ አይደለም። ሌላ ይምረጡ።"),
    "accepted": ("{name} accepted. You can start chatting.", "{name} ተቀብለዋል። ውይይት መጀመር ይችላሉ።"),
    "rejected": ("{name} can't take your request. Please choose another.",
                 "{name} ጥያቄዎን መቀበል አልቻሉም። እባክዎ ሌላ ይምረጡ።"),
    "request_full": ("{name} is now full. Please choose another.", "{name} አሁን ሞልተዋል። እባክዎ ሌላ ይምረጡ።"),
    "expired": ("No reply from {name}. Please choose another.", "ከ{name} ምላሽ የለም። እባክዎ ሌላ ይምረጡ።"),
    "no_requests": ("You have no requests waiting.", "እየጠበቀ ያለ ጥያቄ የለም።"),
    "cancel": ("Cancel request to {name}", "ለ{name} የላኩትን ሰርዝ"),
    "cancelled": ("Request cancelled.", "ጥያቄው ተሰርዟል።"),
    "gone": ("This request is no longer available.", "ይህ ጥያቄ ከአሁን በኋላ የለም።"),
    "in_chat": ("You're chatting with {name}. End this chat and find another?",
                "ከ{name} ጋር እየተወያዩ ነው። ይህን ጨርሰው ሌላ ይፈልጉ?"),
    "confirm_end": ("End your chat with {name}?", "ከ{name} ጋር ያለውን ውይይት ይጨርሱ?"),
    "yes_end": ("End Chat", "ውይይት ጨርስ"),
    "keep": ("Keep Chatting", "ውይይቱን ቀጥል"),
    "ended": ("Chat with {name} ended.", "ከ{name} ጋር ያለው ውይይት አብቅቷል።"),
    "not_connected": ("You're not in a chat. Tap Find Counselor.", "በውይይት ውስጥ አይደሉም። «አማካሪ ፈልግ» ይጫኑ።"),
    "no_history": ("No messages yet.", "እስካሁን መልዕክት የለም።"),
    "blocked_type": ("Contacts and locations are not sent, to protect your identity.",
                     "ማንነትዎን ለመጠበቅ አድራሻና ስልክ ቁጥር አይላክም።"),
    "failed": ("Your message could not be delivered.", "መልዕክትዎ አልደረሰም።"),
    "confirm_report": ("Send a report about this chat to the admins?", "ስለዚህ ውይይት ለአስተዳዳሪዎች ሪፖርት ይላክ?"),
    "yes_report": ("Send Report", "ሪፖርት ላክ"),
    "reported": ("Your report was sent.", "ሪፖርትዎ ተልኳል።"),
    "urgent": ("If you are in immediate danger, contact emergency services or go to the nearest hospital now, "
               "and tell someone near you whom you trust. Our admins have been alerted.",
               "አስቸኳይ አደጋ ውስጥ ከሆኑ አሁኑኑ የአደጋ ጊዜ አገልግሎት ያግኙ ወይም በአቅራቢያ ወዳለ ሆስፒታል ይሂዱ፤ ለሚያምኑት ሰውም ይንገሩ። "
               "አስተዳዳሪዎቻችን እንዲያውቁ ተደርጓል።"),
    "help": ("Find Counselor: choose who to ask.\nMy Requests: view or cancel waiting requests.\n"
             "End Chat: finish the current chat.\nMy Topics: change your topics.\n"
             "Once accepted, what you send here goes to your counselor. Reply and edit as usual.\n"
             "To delete for both of you, reply /del to your own message.",
             "አማካሪ ፈልግ፦ የሚጠይቁትን ይምረጡ።\nጥያቄዎቼ፦ እየጠበቁ ያሉትን ይመልከቱ ወይም ይሰርዙ።\nውይይት ጨርስ፦ ውይይቱን ያብቁ።\n"
             "ርዕሶቼ፦ ርዕሶችዎን ይቀይሩ።\nከተቀበሉ በኋላ እዚህ የሚልኩት ለአማካሪዎ ይደርሳል።\nለሁለታችሁም ለማጥፋት ለራስዎ መልዕክት /del ብለው ይመልሱ።"),
    "r_deleted": ("Deleted user", "መረጃውን ያጠፋ ተጠቃሚ"),
    "d_button": ("Delete My Data", "መረጃዬን አጥፋ"),
    "d_confirm": ("Delete your account, topics and chat history? Open chats and requests will end. This cannot "
                  "be undone. Messages already shown in Telegram stay there, and safety reports are kept. A bare record of "
                  "chats from the last 48 hours (Telegram IDs and times) stays that long so they can still be reported.",
                  "መለያዎን፣ ርዕሶችዎን እና የውይይት ታሪክዎን ይጥፉ? ክፍት ውይይቶችና ጥያቄዎች ይዘጋሉ። መመለስ አይቻልም። "
                  "ቴሌግራም ላይ የታዩ መልዕክቶች እዚያው ይቆያሉ፤ የደህንነት ሪፖርቶችም ይቀመጣሉ። ሪፖርት ማድረግ እንዲቻል ባለፉት 48 ሰዓታት የነበሩ "
                  "ውይይቶች አጭር መዝገብ (የቴሌግራም መለያ እና ሰዓት) ለ48 ሰዓት ይቆያል።"),
    "d_yes": ("Delete Everything", "ሁሉንም አጥፋ"),
    "d_no": ("Keep My Data", "መረጃዬን አቆይ"),
    "d_done": ("Your data was deleted. Send /start to begin again.", "መረጃዎ ጠፍቷል። እንደገና ለመጀመር /start ይላኩ።"),
    "counselor_renamed": ("Your counselor {old} is now called {new}.", "አማካሪዎ {old} ስማቸውን ወደ {new} ቀይረዋል።"),
    "edited": ("edited", "ተስተካክሏል"),
    "edit_failed": ("The other side still sees the old message.", "ሌላኛው ወገን አሁንም የድሮውን መልዕክት ያያል።"),
    "del_how": ("To delete for both of you, reply /del to your own message.",
                "ለሁለታችሁም ለማጥፋት ለራስዎ መልዕክት /del ብለው ይመልሱ።"),
    "del_failed": ("It could not be deleted. Telegram only allows this for 48 hours.",
                   "ማጥፋት አልተቻለም። ቴሌግራም ይህን የሚፈቅደው ለ48 ሰዓት ብቻ ነው።"),
    "error": ("Something went wrong. Please try again.", "ችግር ተፈጥሯል። እባክዎ እንደገና ይሞክሩ።"),
}

# Settings, then everything a counselor reads
MESSAGES.update({
    "s_title": ("Settings\nNickname: {nickname}", "ቅንብሮች\nቅጽል ስም፦ {nickname}"),
    "s_counselor": ("Sex: {sex}\nSpots: {spots}\nStatus: {status}", "ጾታ፦ {sex}\nቦታዎች፦ {spots}\nሁኔታ፦ {status}"),
    "s_language": ("Language", "ቋንቋ"),
    "s_nickname": ("Nickname", "ቅጽል ስም"),
    "s_spots": ("Spots", "ቦታዎች"),
    "s_sound": ("Message Sound", "የመልዕክት ድምፅ"),
    "s_requests": ("Request Sound", "የጥያቄ ድምፅ"),
    "s_reminders": ("Reply Reminders", "የምላሽ ማስታወሻ"),
    "s_alerts": ("Free Counselor Alerts", "የነፃ አማካሪ ማሳወቂያ"),
    "on": ("On", "በርቷል"), "off": ("Off", "ጠፍቷል"),
    "available": ("Available", "ዝግጁ"), "away": ("Away", "አልተገኘም"),
    "set_available": ("Set Available", "ዝግጁ አድርግ"), "set_away": ("Set Away", "አልገኝም አድርግ"),
    "s_pick_language": ("Choose your language.", "ቋንቋ ይምረጡ።"),
    "s_saved": ("Saved.", "ተቀምጧል።"),
    "c_menu": ("Choose an option.", "አማራጭ ይምረጡ።"),
    "c_nickname": ("Choose a nickname that users will see (2 to 20 letters or numbers).",
                   "ተጠቃሚዎች የሚያዩትን ቅጽል ስም ይምረጡ (ከ2 እስከ 20 ፊደል ወይም ቁጥር)።"),
    "c_sex": ("What is your sex?", "ጾታዎ ምንድን ነው?"),
    "c_topics": ("Select the topics you can help with, then tap Done.",
                 "ሊረዱባቸው የሚችሉትን ርዕሶች ይምረጡ፣ ከዚያ «ጨርሻለሁ» ይጫኑ።"),
    "c_spots": ("How many users can you counsel at the same time?", "በአንድ ጊዜ ስንት ሰው ማማከር ይችላሉ?"),
    "c_ready": ("You're set and available.", "ተዘጋጅተዋል፤ ዝግጁ ነዎት።"),
    "c_topics_saved": ("Topics saved.", "ርዕሶች ተቀምጠዋል።"),
    "c_help": ("Accept or Reject new requests.\nMy Counselees: your open chats.\n"
               "Reply to a user's message to answer that user. Edit messages as usual.\n"
               "To delete for both sides, reply /del to your own message.\n"
               "Settings: language, sound, topics, spots, availability.\nEnd Chat ends only the chat you have open.",
               "አዳዲስ ጥያቄዎችን ይቀበሉ ወይም ይከልክሉ።\nተማካሪዎቼ፦ ክፍት ውይይቶች።\n"
               "ለተጠቃሚ ለመመለስ መልዕክቱን Reply ያድርጉ።\nለሁለቱም ለማጥፋት ለራስዎ መልዕክት /del ብለው ይመልሱ።\n"
               "ቅንብሮች፦ ቋንቋ፣ ድምፅ፣ ርዕሶች፣ ቦታዎች፣ ሁኔታ።\nውይይት ጨርስ የከፈቱትን ብቻ ይዘጋል።"),
    "c_counts": ("Open chats: {open} of {limit}. Waiting requests: {waiting}.",
                 "ክፍት ውይይቶች፦ {open} ከ {limit}። የሚጠብቁ ጥያቄዎች፦ {waiting}።"),
    "c_open_thread": ("Open a user's thread to chat:", "ለመወያየት የተጠቃሚውን ክፍል ይክፈቱ፦"),
    "c_choose": ("Choose who to chat with, or just reply to their message.",
                 "የሚያወሩትን ይምረጡ፣ ወይም መልዕክታቸውን Reply ያድርጉ።"),
    "c_no_thread": ("Open a user's thread first.", "መጀመሪያ የተጠቃሚውን ክፍል ይክፈቱ።"),
    "c_no_chat": ("Choose a chat in My Counselees first.", "መጀመሪያ «ተማካሪዎቼ» ውስጥ ውይይት ይምረጡ።"),
    "c_confirm_report": ("Report your chat with {name}?", "ከ{name} ጋር ያለውን ውይይት ሪፖርት ያድርጉ?"),
    "c_full": ("Your spots are full. End a chat or raise your spots, then accept.",
               "ቦታዎችዎ ሞልተዋል። ውይይት ይጨርሱ ወይም ቦታ ይጨምሩ፣ ከዚያ ይቀበሉ።"),
    "c_previous": ("You are still in your previous chat. Switch in My Counselees.",
                   "አሁንም በቀድሞው ውይይት ውስጥ ነዎት። «ተማካሪዎቼ» ውስጥ ይቀይሩ።"),
    "c_started": ("Chat started with {name}.", "ከ{name} ጋር ውይይት ተጀምሯል።"),
    "c_taken": ("{name}'s request is no longer available.", "የ{name} ጥያቄ ከአሁን በኋላ የለም።"),
    "c_closed_full": ("{name}'s request closed because your spots are full.", "ቦታዎ ስለሞላ የ{name} ጥያቄ ተዘግቷል።"),
    "c_declined": ("Request declined.", "ጥያቄውን አልተቀበሉም።"),
    "c_expired": ("This request has expired.", "የጥያቄው ጊዜ አልፏል።"),
    "c_accept": ("Accept", "ተቀበል"), "c_reject": ("Reject", "አትቀበል"),
    "c_card": ("New request from {name}\nSex: {sex}\nLanguage: {language}\nTopics: {topics}",
               "አዲስ ጥያቄ ከ{name}\nጾታ፦ {sex}\nቋንቋ፦ {language}\nርዕሶች፦ {topics}"),
    "c_reminder": ("A message is waiting for your reply. See My Counselees.",
                   "ምላሽዎን የሚጠብቅ መልዕክት አለ። «ተማካሪዎቼ» ይመልከቱ።"),
    "c_now": ("Now chatting with {name}.", "አሁን ከ{name} ጋር እየተወያዩ ነው።"),
    "c_ended_already": ("That chat has ended.", "ያ ውይይት አብቅቷል።"),
    "c_not_thread": ("Not sent. Open an active user's thread.", "አልተላከም። ንቁ የሆነ የተጠቃሚ ክፍል ይክፈቱ።"),
    "c_not_ended": ("Not sent. That chat has ended.", "አልተላከም። ያ ውይይት አብቅቷል።"),
    "c_not_unclear": ("Not sent. I can't tell which chat that reply is for.", "አልተላከም። ምላሹ ለየትኛው ውይይት እንደሆነ አልታወቀም።"),
    "c_not_choose": ("Not sent. Reply to a user's message, or choose a chat in My Counselees.",
                     "አልተላከም። የተጠቃሚ መልዕክት Reply ያድርጉ ወይም «ተማካሪዎቼ» ውስጥ ይምረጡ።"),
    "c_renamed": ("{old} is now called {new}.", "{old} ስማቸውን ወደ {new} ቀይረዋል።"),
    "c_bad_nickname": ("That nickname can't be used. Try another.", "ይህን ቅጽል ስም መጠቀም አይቻልም። ሌላ ይሞክሩ።"),
})

MESSAGES.update({
    "r_none": ("There is no chat to report. You can report a chat for 48 hours after it ends.",
               "ሪፖርት የሚደረግ ውይይት የለም። ውይይት ካበቃ በኋላ ለ48 ሰዓት ሪፖርት ማድረግ ይቻላል።"),
    "r_which": ("Which chat do you want to report?", "የትኛውን ውይይት ሪፖርት ማድረግ ይፈልጋሉ?"),
    "r_ended": ("ended", "አብቅቷል"),
    "r_why": ("Why are you reporting this chat? Choosing a reason sends the report to the admins.",
              "ይህን ውይይት ለምን ሪፖርት ያደርጋሉ? ምክንያት ሲመርጡ ሪፖርቱ ለአስተዳዳሪዎች ይላካል።"),
    "r_h": ("Harassment", "ትንኮሳ"),
    "r_i": ("Inappropriate Content", "ተገቢ ያልሆነ ይዘት"),
    "r_p": ("Asked For Personal Details", "የግል መረጃ ጠይቀዋል"),
    "r_o": ("Other", "ሌላ"),
    "r_duplicate": ("You already reported this chat.", "ይህን ውይይት አስቀድመው ሪፖርት አድርገዋል።"),
    "r_saved": ("Your report was saved. No admin could be alerted yet.",
                "ሪፖርትዎ ተቀምጧል። እስካሁን አስተዳዳሪ ማሳወቅ አልተቻለም።"),
    "blocked": ("You can no longer use this service.", "ከአሁን በኋላ ይህን አገልግሎት መጠቀም አይችሉም።"),
})

LANGUAGES = ["English", "Amharic"]
SEXES = {"male": ("Male", "ወንድ"), "female": ("Female", "ሴት")}


def idx(lang):
    return 1 if lang == "Amharic" else 0


def t(key, lang="English", **kw):
    pair = MESSAGES[key]
    return (pair[idx(lang)] or pair[0]).format(**kw)


def label(action, lang="English"):
    b = BUTTONS[action]
    return b[idx(lang)] or b[0]


def action_of(text):
    """Which button a typed text is, in either language."""
    return next((a for a, b in BUTTONS.items() if text in b[:2]), None)


def sex_of(text):
    return next((k for k, v in SEXES.items() if text in v), None)
