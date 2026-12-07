-- Open in Script Editor and press Run. No terminal commands or administrator access required.
set skillNames to {"language-drill-practice", "language-drill-setup", "language-drill-manage-connection"}
set sourceFolder to POSIX path of (choose folder with prompt "展開した language-drill-skills フォルダを選んでください")
set homeFolder to POSIX path of (path to home folder)
set destinationFolder to homeFolder & ".agents/skills/"

repeat with skillName in skillNames
	set skillSource to sourceFolder & skillName & "/SKILL.md"
	try
		do shell script "/bin/test -f " & quoted form of skillSource
		do shell script "/bin/test ! -L " & quoted form of (destinationFolder & skillName)
		do shell script "if /bin/test -e " & quoted form of (destinationFolder & skillName) & "; then /bin/test -d " & quoted form of (destinationFolder & skillName) & "; fi"
	on error
		display alert "SKILLのフォルダを確認してください。" message "3つのSKILLが揃ったフォルダを選択してください。保存先のシンボリックリンクは変更しません。"
		return
	end try
end repeat

display dialog "3つの言語ドリルSKILLをこのMacへ入れます。同名のSKILLは更新します。旧版のバックアップは作成しません。MCP・キー・トンネルの設定は変更しません。" buttons {"キャンセル", "インストール／更新"} default button "インストール／更新" cancel button "キャンセル"
do shell script "/bin/mkdir -p " & quoted form of destinationFolder
set stageFolder to do shell script "/usr/bin/mktemp -d " & quoted form of (homeFolder & ".agents/.language-drill-install.XXXXXX")
try
	repeat with skillName in skillNames
		do shell script "/usr/bin/ditto " & quoted form of (sourceFolder & skillName) & " " & quoted form of (stageFolder & "/" & skillName)
	end repeat
	do shell script "/bin/mkdir -p " & quoted form of (stageFolder & "/previous")
	repeat with skillName in skillNames
		set targetFolder to destinationFolder & skillName
		set oldFolder to stageFolder & "/previous/" & skillName
		set hadPrevious to false
		try
			do shell script "/bin/test -e " & quoted form of targetFolder
			set hadPrevious to true
		end try
		if hadPrevious then do shell script "/bin/mv " & quoted form of targetFolder & " " & quoted form of oldFolder
		try
			do shell script "/bin/mv " & quoted form of (stageFolder & "/" & skillName) & " " & quoted form of targetFolder
		on error messageText
			if hadPrevious then do shell script "/bin/mv " & quoted form of oldFolder & " " & quoted form of targetFolder
			error messageText
		end try
	end repeat
	do shell script "/bin/rm -rf " & quoted form of stageFolder
on error
	do shell script "/bin/rm -rf " & quoted form of stageFolder
	display alert "保存できませんでした。" message "Macのファイルアクセス許可と保存先を確認し、もう一度実行してください。"
	return
end try
display dialog "SKILLを保存しました。ChatGPT／CodexのSKILL一覧で language-drill-setup を選び、『このMacでセットアップして』と依頼してください。表示されなければアプリを再起動してください。" buttons {"完了"} default button "完了"
