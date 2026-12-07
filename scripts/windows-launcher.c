#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif
#include <windows.h>
#include <wchar.h>
#include <shellapi.h>

static BOOL queue_arguments(const wchar_t *directory, const wchar_t *args) {
    wchar_t temporary[MAX_PATH], request[MAX_PATH];
    int count = 0;
    LPWSTR *arguments = CommandLineToArgvW(GetCommandLineW(), &count);
    if (!arguments) return FALSE;
    if (!*args || count < 2) {
        LocalFree(arguments);
        return TRUE;
    }
    if (!GetTempFileNameW(directory, L"bt", 0, temporary)) {
        LocalFree(arguments);
        return FALSE;
    }
    HANDLE file = CreateFileW(temporary, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    BOOL success = file != INVALID_HANDLE_VALUE;
    if (success) {
        for (int index = 1; index < count && success; ++index) {
            DWORD written = 0;
            DWORD size = (DWORD)((wcslen(arguments[index]) + 1) * sizeof(wchar_t));
            success = WriteFile(file, arguments[index], size, &written, NULL) && written == size;
        }
        CloseHandle(file);
        swprintf(request, MAX_PATH, L"%ls.request", temporary);
        success = success && MoveFileExW(temporary, request, 0);
    }
    if (!success) DeleteFileW(temporary);
    LocalFree(arguments);
    return success;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR args, int show) {
    (void)instance; (void)previous; (void)show;
    wchar_t root[32768], python[32768], command[32768];
    DWORD length=GetModuleFileNameW(NULL,root,32768);
    if (!length || length>=32768) return 1;
    wchar_t *slash=wcsrchr(root,L'\\');
    if (!slash) return 1;
    *slash=0;
    wchar_t directory[MAX_PATH], lock_path[MAX_PATH];
    DWORD local_length = GetEnvironmentVariableW(L"LOCALAPPDATA", directory, MAX_PATH);
    if (!local_length || local_length >= MAX_PATH - 70) return 1;
    wcscat(directory, L"\\BachThienPlayer-Inbox");
    if (!CreateDirectoryW(directory, NULL) && GetLastError() != ERROR_ALREADY_EXISTS) return 1;
    if (!queue_arguments(directory, args)) return 1;
    swprintf(lock_path, MAX_PATH, L"%ls\\launcher.lock", directory);
    HANDLE lock = CreateFileW(lock_path, GENERIC_READ | GENERIC_WRITE, 0, NULL,
                              OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (lock == INVALID_HANDLE_VALUE) return GetLastError() == ERROR_SHARING_VIOLATION ? 0 : 1;
    if (!SetEnvironmentVariableW(L"BACH_PLAYER_INBOX", directory) || 2*wcslen(root)+100>=32768) {
        CloseHandle(lock);
        return 1;
    }
    swprintf(python,32768,L"%ls\\python\\pythonw.exe",root);
    swprintf(command,32768,L"\"%ls\" \"%ls\\launch.py\"",python,root);
    STARTUPINFOW startup={0}; PROCESS_INFORMATION process={0}; startup.cb=sizeof(startup);
    if (!CreateProcessW(python,command,NULL,NULL,FALSE,CREATE_NO_WINDOW,NULL,root,&startup,&process)) {
        MessageBoxW(NULL,L"Hay giai nen TOAN BO ZIP, roi mo BachThienPlayer.exe. Giu thu muc python va player canh executable.",L"Bách Thiện Xuyên Không Vạn Giới MP3 MP4 v0.4.3",MB_OK|MB_ICONERROR);
        CloseHandle(lock);
        return 1;
    }
    WaitForSingleObject(process.hProcess,INFINITE);
    DWORD code=1;GetExitCodeProcess(process.hProcess,&code);
    CloseHandle(process.hThread);CloseHandle(process.hProcess);
    CloseHandle(lock);
    if (code) MessageBoxW(NULL,L"Khong khoi dong duoc ung dung. Chay Kiem-tra.cmd; xem log tai %LOCALAPPDATA%\\ThienMediaPlayer\\logs\\startup.log.",L"Bách Thiện Xuyên Không Vạn Giới MP3 MP4 v0.4.3",MB_OK|MB_ICONERROR);
    return (int)code;
}
