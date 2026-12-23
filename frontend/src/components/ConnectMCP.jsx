import { useState } from "react";
import {
  X,
  Check,
  CalendarDays,
  CheckSquare,
  NotebookPen,
  Bell,
  Plug
} from "lucide-react";

function ConnectMCP({ onClose }) {
  const [selectedApp, setSelectedApp] = useState(null);

  const apps = [
    {
      id: "todo",
      name: "Todo",
      description: "Manage your tasks and to-do lists",
      icon: CheckSquare
    },
    {
      id: "calendar",
      name: "Google Calendar",
      description: "Manage events and schedules",
      icon: CalendarDays
    },
    {
      id: "notes",
      name: "Notes",
      description: "Create and manage your notes",
      icon: NotebookPen
    },
    {
      id: "reminders",
      name: "Reminders",
      description: "Manage your reminders",
      icon: Bell
    }
  ];

  const handleConnect = () => {
    if (!selectedApp) return;

    console.log("Selected App:", selectedApp);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4">

      <div className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-2xl">

        {/* Header */}
        <div className="mb-6 flex items-center justify-between">

          <div className="flex items-center gap-3">
            <div className="rounded-xl bg-indigo-100 p-3">
              <Plug size={24} className="text-indigo-600" />
            </div>

            <div>
              <h2 className="text-xl font-semibold text-gray-900">
                Connect MCP
              </h2>

              <p className="text-sm text-gray-500">
                Connect your apps to your AI Agent
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="rounded-lg p-2 text-gray-500 hover:bg-gray-100"
          >
            <X size={20} />
          </button>

        </div>

        {/* Apps */}
        <div className="mb-5">
          <h3 className="mb-3 text-sm font-semibold text-gray-800">
            Available Apps
          </h3>

          <div className="space-y-3">

            {apps.map((app) => {
              const Icon = app.icon;
              const isSelected = selectedApp === app.id;

              return (
                <button
                  key={app.id}
                  onClick={() => setSelectedApp(app.id)}
                  className={`flex w-full items-center justify-between rounded-xl border p-4 text-left transition
                    ${
                      isSelected
                        ? "border-indigo-500 bg-indigo-50"
                        : "border-gray-200 hover:border-indigo-300"
                    }`}
                >

                  <div className="flex items-center gap-3">

                    <div className="rounded-lg bg-gray-100 p-2.5">
                      <Icon size={22} className="text-indigo-600" />
                    </div>

                    <div>
                      <p className="font-medium text-gray-900">
                        {app.name}
                      </p>

                      <p className="text-xs text-gray-500">
                        {app.description}
                      </p>
                    </div>

                  </div>

                  {isSelected && (
                    <Check size={20} className="text-indigo-600" />
                  )}

                </button>
              );
            })}

          </div>
        </div>

        {/* Footer */}
        <div className="flex justify-end gap-3 border-t border-gray-100 pt-5">

          <button
            onClick={onClose}
            className="rounded-lg border border-gray-300 px-5 py-2.5 text-sm text-gray-700 hover:bg-gray-100"
          >
            Cancel
          </button>

          <button
            onClick={handleConnect}
            disabled={!selectedApp}
            className="rounded-lg bg-indigo-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Connect App
          </button>

        </div>

      </div>
    </div>
  );
}

export default ConnectMCP;