"use client";

import { useContext, useEffect, useState, type FormEvent } from "react";
import {
  Alert,
  Box,
  Button,
  ButtonBase,
  IconButton,
  MenuItem,
  Skeleton,
  TablePagination,
  TextField,
  Tooltip,
} from "@mui/material";
import {
  CalendarClock,
  CalendarDays,
  Check,
  CircleAlert,
  CircleCheck,
  ClipboardList,
  FileText,
  ListChecks,
  Mail,
  Pencil,
  Phone,
  Plus,
  Search,
} from "lucide-react";
import { WorkspaceAccessContext } from "@/components/workspace-access-context";
import {
  tasksApi,
  type Task,
  type TaskPriority,
  type TaskType,
} from "@/lib/crm-api";
import { CrmEditor, CrmFieldset, crmFields } from "../components/crm-page";
import styles from "./tasks.module.css";

const priorities: TaskPriority[] = ["LOW", "MEDIUM", "HIGH", "URGENT"];
const taskTypes = {
  FOLLOW_UP: { label: "Follow-up", icon: CalendarClock },
  CALL: { label: "Call", icon: Phone },
  MEETING: { label: "Meeting", icon: CalendarDays },
  EMAIL: { label: "Email", icon: Mail },
  RESEARCH: { label: "Research", icon: Search },
  PROPOSAL: { label: "Proposal", icon: FileText },
  CONTRACT: { label: "Contract", icon: FileText },
  OTHER: { label: "Other", icon: ClipboardList },
};
const types = Object.keys(taskTypes) as TaskType[];
const views = [
  { key: "open", label: "Open", icon: ListChecks },
  { key: "overdue", label: "Overdue", icon: CircleAlert },
  { key: "completed", label: "Completed", icon: CircleCheck },
] as const;
type View = (typeof views)[number]["key"];
type Form = {
  title: string;
  type: TaskType;
  priority: TaskPriority;
  due: string;
  id?: string;
};
type RelatedRecord = { lead?: string; contact?: string; opportunity?: string };
const emptyForm: Form = {
  title: "",
  type: "FOLLOW_UP",
  priority: "MEDIUM",
  due: "",
};
const emptyFilters = {
  search: "",
  type: "" as TaskType | "",
  priority: "" as TaskPriority | "",
};
const dateFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" });
const timeFormat = new Intl.DateTimeFormat("en-IN", { timeStyle: "short" });
const priorityLabel = (priority: TaskPriority) =>
  priority[0] + priority.slice(1).toLowerCase();

function viewFilters(view: View): Parameters<typeof tasksApi.list>[0] {
  return {
    status: view === "completed" ? "completed" : "pending",
    due_before: view === "overdue" ? new Date().toISOString() : undefined,
  };
}

function localDateTime(value: string | null) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 16);
}

export default function CrmTasksPage() {
  const access = useContext(WorkspaceAccessContext);
  const writable = Boolean(
    access && access.workspace_writable !== false && access.role !== "AUDITOR",
  );
  const [view, setView] = useState<View>("open");
  const [filters, setFilters] = useState(emptyFilters);
  const { search, type, priority } = filters;
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);
  const [result, setResult] =
    useState<Awaited<ReturnType<typeof tasksApi.list>>>();
  const [counts, setCounts] = useState<Partial<Record<View, number>>>({});
  const [loadError, setLoadError] = useState(false);
  const [actionError, setActionError] = useState("");
  const [form, setForm] = useState<Form>();
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [completing, setCompleting] = useState<string>();
  const [refresh, setRefresh] = useState(0);
  const [related, setRelated] = useState<RelatedRecord>({});

  useEffect(() => {
    const query = new URLSearchParams(window.location.search).get("search");
    if (query) setFilters((current) => ({ ...current, search: query }));
  }, []);

  useEffect(() => {
    if (!writable) return;
    const url = new URL(window.location.href);
    if (url.searchParams.get("new") !== "1") return;
    const source = (["lead", "contact", "opportunity"] as const).find((key) =>
      url.searchParams.has(key),
    );
    const record = source && url.searchParams.get(source);
    if (source && record) setRelated({ [source]: record });
    const requestedType = url.searchParams.get("type");
    setForm({
      ...emptyForm,
      type: types.find((item) => item === requestedType) ?? emptyForm.type,
    });
    for (const key of ["new", "type", "lead", "contact", "opportunity"])
      url.searchParams.delete(key);
    window.history.replaceState(window.history.state, "", url);
  }, [writable]);

  useEffect(() => {
    let active = true;
    for (const { key } of views) {
      void tasksApi.list({ ...viewFilters(key), page_size: 1 }).then(
        ({ count }) => {
          if (active) setCounts((current) => ({ ...current, [key]: count }));
        },
        () => {
          if (active)
            setCounts((current) => ({ ...current, [key]: undefined }));
        },
      );
    }
    return () => {
      active = false;
    };
  }, [refresh]);

  useEffect(() => {
    let active = true;
    setResult(undefined);
    setLoadError(false);
    const timer = window.setTimeout(
      () => {
        void tasksApi
          .list({
            ...viewFilters(view),
            search: search.trim(),
            type: type || undefined,
            priority: priority || undefined,
            page: page + 1,
            page_size: pageSize,
          })
          .then(
            (data) => {
              if (active) setResult(data);
            },
            () => {
              if (active) setLoadError(true);
            },
          );
      },
      search.trim() ? 250 : 0,
    );
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [view, search, type, priority, page, pageSize, refresh]);

  function changeFilters(next: Partial<typeof emptyFilters>) {
    setFilters((current) => ({ ...current, ...next }));
    setPage(0);
  }

  function openEditor(task?: Task) {
    setRelated({});
    setFormError("");
    setForm(
      task
        ? {
            id: task.id,
            title: task.title,
            type: task.type,
            priority: task.priority,
            due: localDateTime(task.due_at),
          }
        : emptyForm,
    );
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!writable || !form?.title.trim() || saving) return;
    setSaving(true);
    setFormError("");
    try {
      const { id, title, priority, type, due } = form;
      const payload = {
        title: title.trim(),
        priority,
        type,
        due_at: due ? new Date(due).toISOString() : null,
      };
      if (id) {
        await tasksApi.update(id, payload);
        const stillMatches =
          (!filters.type || filters.type === type) &&
          (!filters.priority || filters.priority === priority) &&
          payload.title.toLowerCase().includes(search.trim().toLowerCase()) &&
          (view !== "overdue" ||
            (payload.due_at && Date.parse(payload.due_at) <= Date.now()));
        if (!stillMatches && result?.results.length === 1 && page > 0) {
          setPage(page - 1);
        }
      } else {
        await tasksApi.create({ ...payload, ...related });
      }
      setRelated({});
      setForm(undefined);
      setRefresh((value) => value + 1);
    } catch {
      setFormError("Could not save the task. Check the details and try again.");
    } finally {
      setSaving(false);
    }
  }

  async function complete(task: Task) {
    if (!writable || completing) return;
    setCompleting(task.id);
    setActionError("");
    try {
      await tasksApi.complete(task.id);
      if (result?.results.length === 1 && page > 0) {
        setPage((current) => (current === page ? current - 1 : current));
      }
      setRefresh((value) => value + 1);
    } catch {
      setActionError("Could not complete the task. Try again.");
    } finally {
      setCompleting(undefined);
    }
  }

  const filtered = Boolean(search || type || priority);
  const dateLabel = view === "completed" ? "Completed on" : "Due date";
  const emptyText = filtered
    ? "No tasks match these filters"
    : {
        open: "No open tasks",
        overdue: "No overdue tasks",
        completed: "No completed tasks",
      }[view];

  return (
    <main className={styles.page}>
      <header className={styles.hero}>
        <div className={styles.heading}>
          <span className={styles.heroIcon}>
            <ClipboardList size={24} aria-hidden="true" />
          </span>
          <div>
            <h1>Tasks &amp; follow-ups</h1>
            <p>Plan your next steps and keep track of what’s due.</p>
          </div>
        </div>
        {writable && (
          <Button
            variant="contained"
            disableElevation
            startIcon={<Plus size={19} />}
            onClick={() => openEditor()}
            sx={{
              flexShrink: 0,
              minHeight: 42,
              borderRadius: 2,
              px: 2,
              bgcolor: "#e1f2e7",
              color: "#133728",
              "&:hover": { bgcolor: "#fff" },
            }}
          >
            New task
          </Button>
        )}
      </header>

      <div className={styles.views} role="group" aria-label="Task views">
        {views.map(({ key, label, icon: Icon }) => (
          <ButtonBase
            key={key}
            className={styles.view}
            data-view={key}
            aria-pressed={view === key}
            aria-controls="crm-task-list"
            onClick={() => {
              setView(key);
              setPage(0);
            }}
          >
            <span className={styles.viewIcon}>
              <Icon size={19} aria-hidden="true" />
            </span>
            <span className={styles.viewLabel}>{label}</span>
            <strong className={styles.viewCount}>
              {counts[key]?.toLocaleString("en-IN") ?? "–"}
            </strong>
          </ButtonBase>
        ))}
      </div>

      <section
        id="crm-task-list"
        className={styles.panel}
        aria-labelledby="crm-task-list-heading"
      >
        <header className={styles.panelHeader}>
          <div className={styles.panelTitle}>
            <h2 id="crm-task-list-heading">Task list</h2>
            {result && (
              <span role="status">
                {result.count.toLocaleString("en-IN")}{" "}
                {result.count === 1 ? "task" : "tasks"}
              </span>
            )}
          </div>
          <div className={styles.filters}>
            <label className={styles.search}>
              <span>Search tasks</span>
              <span className={styles.searchField}>
                <Search size={17} aria-hidden="true" />
                <input
                  type="search"
                  placeholder="Search by title"
                  value={search}
                  onChange={(event) =>
                    changeFilters({ search: event.target.value })
                  }
                />
              </span>
            </label>
            <label>
              <span>Type</span>
              <select
                value={type}
                onChange={(event) =>
                  changeFilters({ type: event.target.value as TaskType | "" })
                }
              >
                <option value="">All types</option>
                {types.map((item) => (
                  <option key={item} value={item}>
                    {taskTypes[item].label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Priority</span>
              <select
                value={priority}
                onChange={(event) =>
                  changeFilters({
                    priority: event.target.value as TaskPriority | "",
                  })
                }
              >
                <option value="">All priorities</option>
                {priorities.map((item) => (
                  <option key={item} value={item}>
                    {priorityLabel(item)}
                  </option>
                ))}
              </select>
            </label>
            {filtered && (
              <Button
                className={styles.clear}
                onClick={() => changeFilters(emptyFilters)}
              >
                Clear filters
              </Button>
            )}
          </div>
        </header>

        {actionError && (
          <Alert severity="error" onClose={() => setActionError("")}>
            {actionError}
          </Alert>
        )}
        {loadError ? (
          <div className={styles.empty}>
            <Alert
              severity="error"
              action={
                <Button onClick={() => setRefresh((value) => value + 1)}>
                  Retry
                </Button>
              }
            >
              Could not load tasks.
            </Alert>
          </div>
        ) : !result ? (
          <div
            className={styles.loading}
            role="status"
            aria-label="Loading tasks"
          >
            {[0, 1, 2].map((index) => (
              <Skeleton key={index} variant="rounded" height={54} />
            ))}
          </div>
        ) : result.results.length ? (
          <>
            <div
              className={styles.columns}
              data-writable={writable}
              aria-hidden="true"
            >
              <span>Task</span>
              <span>Priority</span>
              <span>{dateLabel}</span>
              {writable && <span>Actions</span>}
            </div>
            <ul className={styles.list} role="list">
              {result.results.map((task) => {
                const { icon: Icon, label } = taskTypes[task.type];
                const dateValue =
                  view === "completed" ? task.completed_at : task.due_at;
                const date = dateValue ? new Date(dateValue) : null;
                const overdue =
                  !task.completed_at && date && date.getTime() < Date.now();
                return (
                  <li
                    key={task.id}
                    className={styles.row}
                    data-writable={writable}
                  >
                    <div className={styles.task}>
                      <span className={styles.taskIcon}>
                        <Icon size={18} aria-hidden="true" />
                      </span>
                      <div>
                        <h3>{task.title}</h3>
                        <p>
                          {label}
                          {task.assigned_to_name &&
                            ` · ${task.assigned_to_name}`}
                        </p>
                      </div>
                    </div>
                    <div className={styles.priority}>
                      <span
                        className={styles.badge}
                        data-priority={task.priority}
                      >
                        <span className={styles.srOnly}>Priority: </span>
                        {priorityLabel(task.priority)}
                      </span>
                    </div>
                    <div className={styles.schedule}>
                      <div className={styles.date}>
                        <CalendarDays size={16} aria-hidden="true" />
                        {date && dateValue ? (
                          <time dateTime={dateValue}>
                            <span className={styles.srOnly}>{dateLabel}: </span>
                            {dateFormat.format(date)}{" "}
                            <span>{timeFormat.format(date)}</span>
                          </time>
                        ) : (
                          <span>
                            {view === "completed" ? "–" : "No due date"}
                          </span>
                        )}
                      </div>
                      {overdue && (
                        <span className={styles.overdue}>Overdue</span>
                      )}
                    </div>
                    {writable && (
                      <div className={styles.actions}>
                        <Tooltip title="Edit task">
                          <IconButton
                            size="small"
                            aria-label={`Edit ${task.title}`}
                            onClick={() => openEditor(task)}
                            disabled={Boolean(completing)}
                            sx={{
                              border: "1px solid",
                              borderColor: "divider",
                              borderRadius: 1.5,
                              width: 36,
                              height: 36,
                            }}
                          >
                            <Pencil size={16} />
                          </IconButton>
                        </Tooltip>
                        {!task.completed_at && (
                          <Button
                            size="small"
                            variant="outlined"
                            startIcon={<Check size={16} />}
                            disabled={Boolean(completing)}
                            aria-label={`Complete ${task.title}`}
                            onClick={() => void complete(task)}
                            sx={{ minHeight: 36, borderRadius: 1.5 }}
                          >
                            {completing === task.id
                              ? "Completing…"
                              : "Complete"}
                          </Button>
                        )}
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </>
        ) : (
          <div className={styles.empty}>
            <span className={styles.emptyIcon} aria-hidden="true">
              {filtered ? <Search size={24} /> : <ListChecks size={24} />}
            </span>
            <p>{emptyText}</p>
          </div>
        )}
        {result && result.count > 0 && (
          <TablePagination
            component="div"
            className={styles.pagination}
            count={result.count}
            rowsPerPage={pageSize}
            page={page}
            onPageChange={(_, value) => setPage(value)}
            onRowsPerPageChange={(event) => {
              setPageSize(Number(event.target.value));
              setPage(0);
            }}
            rowsPerPageOptions={[10, 25, 50]}
            sx={{
              "& .MuiTablePagination-toolbar": {
                flexWrap: "wrap",
                columnGap: 1,
              },
            }}
          />
        )}
      </section>

      {form && writable && (
        <CrmEditor
          title={form.id ? "Edit task" : "New task"}
          icon={ClipboardList}
          onClose={() => setForm(undefined)}
          onSubmit={save}
          busy={saving}
          disabled={!form.title.trim()}
          submitLabel="Save task"
        >
          {formError && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {formError}
            </Alert>
          )}
          <CrmFieldset title="Task details">
            <Box sx={{ ...crmFields, "& label": undefined }}>
              <Box sx={{ gridColumn: "1 / -1" }}>
                <TextField
                  label="Title"
                  required
                  autoFocus
                  value={form.title}
                  onChange={(event) =>
                    setForm({ ...form, title: event.target.value })
                  }
                  slotProps={{ htmlInput: { maxLength: 200 } }}
                />
              </Box>
              <TextField
                label="Type"
                select
                value={form.type}
                onChange={(event) =>
                  setForm({ ...form, type: event.target.value as TaskType })
                }
              >
                {types.map((type) => (
                  <MenuItem key={type} value={type}>
                    {taskTypes[type].label}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                label="Priority"
                select
                value={form.priority}
                onChange={(event) =>
                  setForm({
                    ...form,
                    priority: event.target.value as TaskPriority,
                  })
                }
              >
                {priorities.map((priority) => (
                  <MenuItem key={priority} value={priority}>
                    {priorityLabel(priority)}
                  </MenuItem>
                ))}
              </TextField>
            </Box>
          </CrmFieldset>
          <CrmFieldset title="Schedule">
            <TextField
              label="Due date"
              type="datetime-local"
              fullWidth
              slotProps={{ inputLabel: { shrink: true } }}
              value={form.due}
              onChange={(event) =>
                setForm({ ...form, due: event.target.value })
              }
            />
          </CrmFieldset>
        </CrmEditor>
      )}
    </main>
  );
}
