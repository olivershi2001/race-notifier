-- Sends one message via Messages.app.
--
--   osascript send_imessage.applescript group_chat "<chat id>"  "<text>"
--   osascript send_imessage.applescript phone      "+15551234567" "<text>"
--
-- Arguments arrive via argv and are never interpolated into the script source,
-- so quotes, emoji and newlines in the message body are safe.
on run argv
	set kindArg to item 1 of argv
	set targetId to item 2 of argv
	set msgText to item 3 of argv

	tell application "Messages"
		if kindArg is "group_chat" then
			send msgText to (a reference to chat id targetId)
		else
			-- A phone number or email. Prefer an existing 1:1 thread; fall back
			-- to resolving the person directly.
			try
				send msgText to (a reference to chat id ("iMessage;-;" & targetId))
			on error
				send msgText to (1st participant whose handle is targetId)
			end try
		end if
	end tell
	return "ok"
end run
