import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import FluentUI

Item {
    id: root
    property string configName: ""
    property string taskName: "Todo"
    property var statusData: ({})

    function refreshStatus() {
        if (configName === "")
            return
        const raw = process_manager.gui_todo_status(configName)
        try {
            statusData = JSON.parse(raw)
        } catch (e) {
            console.error("TodoStatus: failed to parse status", e, raw)
        }
    }

    onConfigNameChanged: refreshStatus()
    Component.onCompleted: refreshStatus()

    Timer {
        interval: 5000
        repeat: true
        running: root.configName !== ""
        onTriggered: root.refreshStatus()
    }

    Flickable {
        anchors.fill: parent
        clip: true
        contentWidth: width
        contentHeight: contentColumn.implicitHeight + 24

        ColumnLayout {
            id: contentColumn
            x: 12
            y: 12
            width: parent.width - 24
            spacing: 12

            FluText {
                text: "日常和周常任务完成情况"
                font: FluTextStyle.Subtitle
                Layout.fillWidth: true
            }

            FluText {
                text: statusData.date ? ("服务器日期：" + statusData.date + "    周起始：" + statusData.week_start) : "正在读取任务状态…"
                font: FluTextStyle.Caption
                Layout.fillWidth: true
            }

            FluText {
                text: "仅显示已启用任务，每 5 秒刷新。"
                font: FluTextStyle.Caption
                opacity: 0.75
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
            }

            Repeater {
                model: [
                    {title: "日常任务", key: "daily"},
                    {title: "周常任务", key: "weekly"}
                ]

                delegate: FluArea {
                    id: section
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: sectionColumn.implicitHeight + 24

                    ColumnLayout {
                        id: sectionColumn
                        anchors.fill: parent
                        anchors.margins: 12
                        spacing: 8

                        FluText {
                            text: modelData.title
                            font: FluTextStyle.Subtitle
                            Layout.fillWidth: true
                        }

                        FluText {
                            property var groupData: root.statusData[modelData.key] || ({})
                            text: "已完成 " + (groupData.completed || 0) + " / 总计 " + (groupData.total || 0)
                                  + "    未完成 " + (groupData.pending || 0)
                            font: FluTextStyle.Body
                            Layout.fillWidth: true
                        }

                        Repeater {
                            property var groupData: root.statusData[modelData.key] || ({})
                            model: groupData.items || []

                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                implicitHeight: 36
                                radius: 6
                                color: FluTheme.dark ? Qt.rgba(1, 1, 1, 0.04) : Qt.rgba(0, 0, 0, 0.035)

                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: 10
                                    anchors.rightMargin: 10

                                    FluText {
                                        text: modelData.title
                                        Layout.fillWidth: true
                                    }
                                    FluText {
                                        text: modelData.task_id === "KekkaiUtilize"
                                              ? ("已蹭卡 " + (modelData.count || 0) + " 次")
                                              : (modelData.completed ? "✓  已完成" : "×  未完成")
                                        color: modelData.task_id === "KekkaiUtilize"
                                               ? (modelData.count > 0 ? "#279354" : "#dc3545")
                                               : (modelData.completed ? "#279354" : "#dc3545")
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
