// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise both edited methods after every link.
#include "changestatecommand.h"
#include "debugoutputcommand.h"
#include <cstdio>

int main()
{
    using namespace QmlDesigner;
    ChangeStateCommand state;
    DebugOutputCommand debug(QStringLiteral("compiler"), DebugOutputCommand::WarningType, {5, 8});
    if (debug.type() != DebugOutputCommand::WarningType || debug.instanceIds().size() != 2)
        return 2;
    std::printf("%d %lld\n", int(state.stateInstanceId()), static_cast<long long>(debug.text().size()));
}
