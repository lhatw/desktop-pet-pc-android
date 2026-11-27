' ����Сѩ ���� ˫�����м��ɣ��޺ڴ������ɷ�������λ�ã�����/��ݷ�ʽ��
' ����Сѩ��������ʱ���ظ�˫������࿪
On Error Resume Next
Dim sh, wd
' ����̶�Ŀ¼���ű�Ų�����������λ��Ҳ����������
wd = "C:\Users\13924\Documents\Trae-CN\temp_20261125_02\desktop-pet\"
Set sh = CreateObject("WScript.Shell")
sh.CurrentDirectory = wd
' �����þ���·����˫��ʱ Explorer �� PATH ��ͨ��û�� Anaconda��
sh.Run """D:\Anaconda\pythonw.exe"" """ & wd & "desktop_pet.py""", 0, False
If Err.Number <> 0 Then
    Err.Clear
    sh.Run "pythonw.exe """ & wd & "desktop_pet.py""", 0, False
    If Err.Number <> 0 Then
        MsgBox "����ʧ�ܣ��Ҳ��� pythonw.exe��", 16, "Сѩ"
    End If
End If
