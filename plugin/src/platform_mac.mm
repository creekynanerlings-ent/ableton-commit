// macOS: the web view (an NSView) inside Live's window, the message shown if
// it can't start, and NSOpenPanel.
#include <string>

#import <Cocoa/Cocoa.h>

namespace dcm::platform {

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

void* showNoWebView(void* parent, int width, int height)
{
    NSView* p = (__bridge NSView*)parent;
    if (!p)
        return nullptr;
    // (WKWebView is part of macOS: this only shows if it fails to start.)
    NSTextField* text = [NSTextField wrappingLabelWithString:
        @"DAW Commit couldn't open its window: the system's web view didn't start.\n\n"
        @"Close this window and open it again. If it keeps happening, restart Live. "
        @"Your music isn't affected: the plug-in passes sound through as before."];
    [text setFrame:NSMakeRect(32, 32, width - 64, height - 64)];
    [text setAutoresizingMask:NSViewWidthSizable | NSViewHeightSizable];
    NSView* box = [[NSView alloc] initWithFrame:NSMakeRect(0, 0, width, height)];
    [box setAutoresizingMask:NSViewWidthSizable | NSViewHeightSizable];
    [box addSubview:text];
    [p addSubview:box];
#if __has_feature(objc_arc)
    return (__bridge_retained void*)box;
#else
    return box; // (alloc's reference: ours until destroyMessage)
#endif
}

void destroyMessage(void* view)
{
    if (!view)
        return;
#if __has_feature(objc_arc)
    NSView* box = (__bridge_transfer NSView*)view;
    [box removeFromSuperview];
#else
    NSView* box = (NSView*)view;
    [box removeFromSuperview];
    [box release];
#endif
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

} // namespace dcm::platform
