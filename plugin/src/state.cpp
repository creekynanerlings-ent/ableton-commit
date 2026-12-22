#include "state.h"

#include "choc/text/choc_JSON.h"

namespace dcm {

std::string encodeState(const State& s)
{
    auto v = choc::value::createObject("DAWCommit");
    v.addMember("project", s.project);
    return choc::json::toString(v);
}

std::optional<State> decodeState(const std::string& bytes)
{
    try {
        auto v = choc::json::parse(bytes);
        if (!v.isObject())
            return std::nullopt;
        State s;
        if (v.hasObjectMember("project") && v["project"].isString())
            s.project = std::string(v["project"].getString());
        return s;
    } catch (...) {
        return std::nullopt;
    }
}

} // namespace dcm
