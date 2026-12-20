// What the plug-in keeps in the Live set: its project folder, as JSON
// ({"project": "<folder>"}), so a newer version can add fields.
#pragma once

#include <optional>
#include <string>

namespace acm {

struct State {
    std::string project; // the Live project folder (UTF-8); "" until one is chosen
};

/// The state as saved: a JSON object.
std::string encodeState(const State&);

/// A saved state; nullopt for bytes that aren't one (an older or broken
/// save: the plug-in then starts without a project).
std::optional<State> decodeState(const std::string& bytes);

} // namespace acm
