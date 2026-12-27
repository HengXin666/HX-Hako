// AutoTimerRow: the auto-backup switch. Turning it on runs `hako install-timer`; the CLI has no command to
// remove the timer, so turning it off explains the systemctl line instead.
//   AutoTimerRow { store: store }
import QtQuick
import QtQuick.Layouts
import HxUi

SettingRow {
    id: row
    required property Store store
    readonly property bool on: !!(store.status && store.status.timers && store.status.timers.auto)
    title: on ? "已开启" : "未开启"
    text: on ? "关闭: systemctl --user disable --now hako-auto.timer" : "打开后自动安装定时器"
    iconName: "timer"
    Layout.fillWidth: true

    Spinner { visible: row.store.isBusy("timer"); running: visible }
    ToggleSwitch {
        checked: row.on
        enabled: !row.store.isBusy("timer")
        onToggled: {
            if (checked && !row.on) row.store.installTimer();
            else if (!checked && row.on) {
                checked = true;
                row.store.notify("关闭定时器请运行: systemctl --user disable --now hako-auto.timer", "info");
            }
        }
    }
}
