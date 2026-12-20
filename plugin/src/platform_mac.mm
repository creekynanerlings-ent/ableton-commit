// macOS: the web view (an NSView) inside Live's window, and NSOpenPanel.
#include <string>

#import <Cocoa/Cocoa.h>

namespace acm::platform {

void attach(void* parent, void* child, int width, int height)
{
    NSView* p = (__bridge NSView*)parent;
    NSView* c = (__bridge NSView*)child;
    if (!p || !c)
        return;
    [c setFrame:NSMakeRect(0, 0, width, height)];
    [c setAutoresizingMask:NSViewWidthSizable | NSViewHeightSizable];
    [p addSubview:c];
}

void resize(void* child, int width, int height)
{
    NSView* c = (__bridge NSView*)child;
    if (c)
        [c setFrame:NSMakeRect(0, 0, width, height)];
}

void detach(void* child)
{
    NSView* c = (__bridge NSView*)child;
    if (c)
        [c removeFromSuperview];
}

std::string chooseFolder(void*, const std::string& start)
{
    @autoreleasepool {
        NSOpenPanel* panel = [NSOpenPanel openPanel];
        [panel setCanChooseDirectories:YES];
        [panel setCanChooseFiles:NO];
        [panel setAllowsMultipleSelection:NO];
        [panel setCanCreateDirectories:NO];
        [panel setMessage:@"Choose the Live project folder (the one with “Ableton Project Info” in it)"];
        [panel setPrompt:@"Choose"];
        if (!start.empty())
            [panel setDirectoryURL:[NSURL fileURLWithPath:[NSString stringWithUTF8String:start.c_str()]]];
        if ([panel runModal] != NSModalResponseOK)
            return {};
        NSURL* url = [[panel URLs] firstObject];
        return url ? std::string([[url path] UTF8String]) : std::string();
    }
}

} // namespace acm::platform
