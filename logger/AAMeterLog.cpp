#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <array>
#include <charconv>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <string>
#include <string_view>

namespace {
namespace fs = std::filesystem;
using View = std::string_view;
HMODULE selfModule{};

struct PluginId {
    virtual const char* GetString(int field) {
        return field >= 0 && field <= 2 ? "AAMeterLog" : nullptr;
    }
    virtual std::int64_t GetField(int field) { return field == 0 ? 2 : 0; }
};

bool number(View text, unsigned expected) {
    unsigned value = 0;
    auto parsed = std::from_chars(text.data(), text.data()+text.size(), value);
    return parsed.ec == std::errc{} && parsed.ptr == text.data()+text.size() && value == expected;
}

// A client script line may be prefixed by a date and time. Never search arbitrary chat text.
View record(View line) {
    if (!line.empty() && line.back() == '\r') line.remove_suffix(1);
    for (int i = 0; i < 3 && !line.starts_with("[SCRIPT CL]"); ++i) {
        auto end = line.find("] ");
        if (!line.starts_with("[") || end == View::npos || end > 32 ||
            line.substr(1,end-1).find_first_not_of("0123456789-:. ") != View::npos) return {};
        line.remove_prefix(end+2);
    }
    if (!line.starts_with("[SCRIPT CL] ")) return {};
    line.remove_prefix(sizeof("[SCRIPT CL] ")-1);
    if (line.starts_with("[info] ")) line.remove_prefix(7);
    if (!line.starts_with("AAM1|") || line.size() > 400 ||
        line.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_|.-+") != View::npos)
        return {};
    return line;
}

struct Writer {
    HANDLE source{INVALID_HANDLE_VALUE}, output{INVALID_HANDLE_VALUE};
    fs::path profile, folder;
    FILETIME launched{};
    ULONGLONG next{};
    unsigned count{}, mapIndex{};
    bool started{}, overlong{}, failed{};
    std::string partial, block;
    std::array<char,65536> buffer{};

    void close() noexcept {
        if (source != INVALID_HANDLE_VALUE) CloseHandle(source);
        if (output != INVALID_HANDLE_VALUE) CloseHandle(output);
        source = output = INVALID_HANDLE_VALUE;
        started = false;
    }
    ~Writer() { close(); }

    void init() {
        wchar_t path[32768]{};
        DWORD length = GetModuleFileNameW(selfModule,path,32768);
        if (!length || length >= 32768) return;
        auto plugins = fs::path(path).parent_path();
        if (_wcsicmp(plugins.filename().c_str(),L"plugins")) return;
        profile = plugins.parent_path();
        folder = profile / L"mods" / L"ht1580.AAMeter" / L"logs";
        FILETIME exitTime{},kernel{},user{};
        started = GetProcessTimes(GetCurrentProcess(),&launched,&exitTime,&kernel,&user) != 0;
    }

    void findLog() {
        WIN32_FIND_DATAW data{};
        auto logs = profile/L"logs";
        if (!fs::is_regular_file(folder.parent_path()/L"mod.json")) return;
        HANDLE search = FindFirstFileW((logs/L"nslog*.txt").c_str(),&data);
        if (search == INVALID_HANDLE_VALUE) return;
        FILETIME latest = launched;
        wchar_t selected[MAX_PATH]{};
        do {
            if (!(data.dwFileAttributes & (FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_REPARSE_POINT)) &&
                CompareFileTime(&data.ftCreationTime,&latest) >= 0) {
                latest = data.ftCreationTime;
                wcscpy_s(selected,data.cFileName);
            }
        } while (FindNextFileW(search,&data));
        FindClose(search);
        if (*selected)
            source = CreateFileW((logs/selected).c_str(),GENERIC_READ,
                FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,nullptr,OPEN_EXISTING,FILE_ATTRIBUTE_NORMAL,nullptr);
    }

    void save() {
        if (output == INVALID_HANDLE_VALUE) {
            fs::create_directories(folder);
            SYSTEMTIME t{};
            GetLocalTime(&t);
            wchar_t name[128]{};
            swprintf_s(name,L"AA-Meter-%04u%02u%02u-%02u%02u%02u-%03u-%lu-%u.log",
                       t.wYear,t.wMonth,t.wDay,t.wHour,t.wMinute,t.wSecond,t.wMilliseconds,GetCurrentProcessId(),mapIndex);
            output = CreateFileW((folder/name).c_str(),GENERIC_WRITE,FILE_SHARE_READ,nullptr,
                                CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
            if (output == INVALID_HANDLE_VALUE) { failed = true; return; }
        }
        DWORD written{};
        if (!WriteFile(output,block.data(),static_cast<DWORD>(block.size()),&written,nullptr)
            || written != block.size()) failed = true;
    }

    void line(View row) {
        if (row.empty() || failed) return;
        if (row == "AAM1|M|start") {
            block.clear();
            if (output != INVALID_HANDLE_VALUE) CloseHandle(output);
            output = INVALID_HANDLE_VALUE;
            ++mapIndex;
            return;
        }
        if (row.starts_with("AAM1|B|")) {
            block.assign(row);
            block += '\n';
            count = 0;
        } else if (!block.empty() && row.starts_with("AAM1|E|")) {
            if (count && number(row.substr(7),count)) {
                block.append(row);
                block += '\n';
                save();
            }
            block.clear();
        } else if (!block.empty() && (row.starts_with("AAM1|G|") || row.starts_with("AAM1|F|"))) {
            auto last = row.find('|',7);
            if (last == View::npos || count >= 4096 || !number(row.substr(7,last-7),count)) {
                block.clear();
                return;
            }
            block.append(row);
            block += '\n';
            ++count;
        }
    }

    void poll(bool finish=false) noexcept {
        if (!started || failed) return;
        ULONGLONG now = GetTickCount64();
        if (!finish && now < next) return;
        next = now + (source == INVALID_HANDLE_VALUE ? 1000 : 250);
        try {
            if (source == INVALID_HANDLE_VALUE) findLog();
            if (source == INVALID_HANDLE_VALUE) return;
            next = now + 250;
            // Bounded sequential reads. No background worker or game memory access.
            for (int batch=0; batch<(finish ? 32 : 1); ++batch) {
                DWORD read{};
                if (!ReadFile(source,buffer.data(),static_cast<DWORD>(buffer.size()),&read,nullptr)) {
                    failed = true;
                    return;
                }
                for (DWORD i=0; i<read; ++i) {
                    char ch = buffer[i];
                    if (ch == '\n') {
                        if (!overlong) line(record(partial));
                        partial.clear();
                        overlong = false;
                    } else if (partial.size() < 512) partial += ch;
                    else overlong = true;
                }
                if (read < buffer.size()) break;
            }
        } catch (...) { failed = true; }
    }
};

Writer writer;
struct PluginCallbacks {
    virtual void Init(HMODULE,const void*,bool) {
        try { writer.init(); } catch (...) { writer.close(); }
    }
    virtual void Finalize() {}
    virtual bool Unload() { writer.poll(true); writer.close(); return true; }
    virtual void OnSqvmCreated(void*) {}
    virtual void OnSqvmDestroying(void*) { writer.poll(true); }
    virtual void OnLibraryLoaded(HMODULE,const char*) {}
    virtual void RunFrame() { writer.poll(); }
};
PluginId id;
PluginCallbacks callbacks;
}

extern "C" __declspec(dllexport) void* CreateInterface(const char* name,int* status) {
    void* result = nullptr;
    if (name && !std::strcmp(name,"PluginId001")) result = &id;
    if (name && !std::strcmp(name,"PluginCallbacks001")) result = &callbacks;
    if (status) *status = result ? 0 : 1;
    return result;
}
BOOL WINAPI DllMain(HINSTANCE module,DWORD reason,LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) selfModule = module;
    return TRUE;
}
