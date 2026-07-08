# Loom — Local Agentic Software Development Framework (Prototype Specification)

## Vision

Loom is a **local-first AI software development framework** that coordinates multiple coding agents working on a Git repository.

Loom is **not** a coding agent itself. Instead, it provides the workflow, orchestration, ticket management, worktree isolation, scheduling and review process around existing coding agents such as Claude Code.

The primary design goal is to enable an individual developer (or small team sharing a repository) to work with multiple autonomous AI developers without requiring GitHub, GitLab, cloud services or external infrastructure.

Everything should run locally and continue to function with **no internet connection**, assuming the configured model backend is reachable (for example a locally hosted OpenAI-compatible API).

---

# Core Principles

* Local-first
* Git-native
* Offline-capable
* Human-controlled
* Specification-driven
* Worktree-first
* Extensible
* Model-agnostic
* Safe by default

Loom should be opinionated about workflow but modular in implementation.

---

# Goals

A developer should be able to run:

```bash
loom init
```

inside any Git repository and immediately gain:

* Local ticket management
* Specification-driven planning
* Multi-agent orchestration
* Automatic Git worktrees
* Automatic Git branches
* Autonomous implementation
* AI code review
* Terminal dashboard
* Fully offline operation

No GitHub, GitLab, SaaS or remote APIs should be required.

---

# High-Level Architecture

```
                 User

                   │

              Loom CLI

                   │

             Loom Core

    ┌────────────┼─────────────┐

 Ticket Store  Scheduler   Dashboard

       │            │

       │        Agent Pool

       │            │

       │      Planner / Worker /
       │      Reviewer Agents

       │            │

       └──── Executor Layer ────┐

                                │

      Claude Code
      Codex CLI
      OpenAI API
      Local LLM
      Future Executors

                                │

                        Git Repository

                         Git Worktrees
```

Loom Core must never directly depend on any particular AI tool.

---

# Repository Layout

```
.ai/

    config.yaml

    tickets/

    suggestions/

    reviews/

    prompts/

    agents/

    logs/

    standards.md

    state/

.worktrees/
```

Nothing outside `.ai/` and `.worktrees/` should be created without explicit user action.

---

# Ticket Format

Tickets are Markdown with frontmatter.

```markdown
---
id: 12
title: Add OAuth refresh endpoint
status: Ready
priority: High
assignee:
reviewer:
depends_on:
---

## Description

...

## Acceptance Criteria

...

## Constraints

...

## Notes

...
```

Git is the persistence layer.

No database is required.

---

# CLI

## Initialise

```
loom init
```

Creates repository structure.

---

## Create ticket

```
loom new
```

or

```
loom new ticket.md
```

---

## Plan from specification

```
loom plan spec.md
```

Planner analyses a specification and creates implementation tickets.

---

## Run scheduler

```
loom run
```

Scheduler continuously:

* assigns work
* launches workers
* launches reviewers
* updates ticket states

---

## Status

```
loom status
```

Shows:

* ticket queue
* active agents
* review queue
* worktrees
* logs

---

## Dashboard

```
loom dashboard
```

Launches a terminal UI.

The dashboard should communicate with Loom Core through a well-defined internal API so that a future web frontend can reuse the same interfaces without changing the orchestration logic.

---

# Executors

Executors are pluggable.

Example configuration:

```yaml
executor:

  provider: claude-code

  model: opus
```

or

```yaml
executor:

  provider: openai

  endpoint: http://localhost:11434/v1

  api_key: dummy

  model: qwen3-coder
```

or

```yaml
executor:

  provider: codex
```

The scheduler should not know which executor is being used.

Executor interface:

```
Plan()

Implement()

Review()

Fix()
```

---

# Offline Support

Loom must function with:

* no internet connection
* no cloud services
* no GitHub
* no GitLab

The only external dependency should be the configured executor endpoint.

This allows:

* Claude Code using local authentication
* Local OpenAI-compatible servers
* Ollama
* LM Studio
* vLLM
* llama.cpp servers
* future providers

---

# Agent Types

Prototype includes:

Planner

Worker

Reviewer

Future agents should be easy to add.

Examples:

Security Reviewer

Performance Reviewer

Documentation Writer

Test Generator

Architecture Reviewer

---

# Specification-Driven Development

This is the primary workflow.

User supplies:

```
spec.md
```

Planner produces:

```
Ticket 1

Ticket 2

Ticket 3
```

Workers implement.

Reviewers validate.

This should be the recommended way to use Loom.

---

# Autonomous Mode

Loom supports two planning modes.

## Conservative Mode (default)

Planner creates initial tickets.

Workers may identify additional work.

Instead of creating tickets automatically they produce:

```
.ai/suggestions/
```

Human reviews.

Human approves.

Suggestions become tickets.

---

## Autonomous Mode

When enabled:

Workers may create additional tickets.

Examples:

* discovered refactor
* prerequisite work
* missing tests
* documentation

New tickets enter the queue automatically.

Autonomous mode must be explicitly enabled in configuration.

---

# Autonomous Safety Limits

To prevent runaway behaviour, autonomous mode must respect configurable limits.

Example defaults:

```yaml
autonomous:

  enabled: false

  max_generated_tickets: 20

  max_active_worktrees: 4

  max_parallel_agents: 4

  max_review_iterations: 3

  max_dependency_depth: 4
```

When limits are reached:

Agents stop creating work.

Human intervention is required.

---

# Worktree Management

Every implementation ticket receives:

* dedicated worktree
* dedicated branch

Example:

```
.worktrees/

ticket-14/

ticket-15/
```

Branch:

```
ticket/15-oauth-refresh
```

No two workers share a working directory.

---

# Review Workflow

Implementation completes.

Scheduler launches reviewer.

Reviewer receives:

* ticket
* acceptance criteria
* coding standards
* architecture guidance
* unit tests
* Git diff

Reviewer returns:

PASS

or

CHANGES REQUESTED

with comments.

If rejected:

Ticket returns to Coding.

---

# Coding Standards

Optional file:

```
.ai/standards.md
```

Included in every planning, implementation and review prompt.

---

# Safety Requirements

Loom should be designed with the assumption that agents occasionally make poor decisions.

Safety mechanisms are required.

## Filesystem Isolation

Agents should only write inside:

* their assigned Git worktree
* `.ai/`

They must never modify:

* parent directories
* sibling repositories
* arbitrary filesystem locations

Future versions should make this pluggable so sandboxing technologies (containers, chroot, virtual filesystems) can be introduced without changing agent logic.

## Controlled Git Operations

Agents may:

* create branches
* commit
* switch within their worktree

They must not:

* force push
* delete branches
* rewrite history
* modify remotes
* push to origin

## Command Execution

Commands executed by agents should pass through a controlled execution layer.

Future policy controls should support:

* allow lists
* deny lists
* interactive approval
* dry-run mode

## Resource Limits

Support configurable limits for:

* concurrent agents
* concurrent worktrees
* planning depth
* review retries
* generated tickets
* execution timeout
* maximum prompt size

---

# Testing Requirements

Loom itself must have a comprehensive automated test suite.

Minimum expectations:

* unit tests for all core components
* scheduler tests
* ticket parser tests
* worktree management tests
* executor interface tests
* review workflow tests

Where practical, components should be designed to allow dependency injection and mocking so they can be tested without invoking real LLMs or Git operations.

---

# Internal Architecture

Core interfaces should be cleanly separated.

Suggested modules:

```
TicketStore

Scheduler

Planner

Executor

Agent

GitWorkspace

Reviewer

PromptEngine

Configuration

EventBus

DashboardAPI
```

Business logic should remain independent of the CLI or user interface.

---

# Dashboard

Prototype should implement a terminal UI using Textual.

The dashboard should consume the same internal API that future clients will use.

Avoid embedding orchestration logic inside the UI.

---

# Future Web Frontend

A browser-based frontend is **not** part of the prototype.

However, Loom Core should expose clear service interfaces so a future web frontend can be added without modifying scheduler or agent code.

The web frontend should eventually support:

* live ticket board
* agent monitoring
* worktree status
* review queue
* logs
* approval of suggested tickets
* autonomous mode controls

The terminal UI should effectively act as the first client of this API-oriented architecture.

---

# Future Extension Points (Out of Scope)

Design with these future capabilities in mind:

* Additional executor backends
* GitLab integration
* GitHub integration
* Vikunja integration
* Jira integration
* Distributed agents
* Remote execution
* Docker sandboxes
* Cost tracking
* Metrics
* Plugin system
* Multi-repository orchestration
* Multi-user mode

None of these should be required for the prototype.

---

# Success Criteria

The prototype is considered successful if the following workflow functions end-to-end:

1. Run `loom init` inside an existing Git repository.
2. Configure Loom to use either Claude Code or a local OpenAI-compatible model endpoint.
3. Create a feature specification (`spec.md`).
4. Run `loom plan spec.md` to generate a dependency-aware set of Markdown tickets.
5. Run `loom run` to:

   * schedule tickets to available worker agents,
   * create isolated Git worktrees and branches,
   * invoke the configured executor to implement each ticket,
   * automatically launch review agents,
   * iterate until reviews pass or retry limits are reached.
6. Observe progress using `loom status` or the terminal dashboard.
7. In conservative mode, review and approve any suggested follow-up tickets before they enter the queue.
8. In autonomous mode, allow agents to generate additional work within configured limits on ticket creation, worktrees, review cycles and execution depth.
9. Inspect the resulting branches and worktrees and manually decide how and when to merge them.

The emphasis of the prototype is on demonstrating a robust orchestration architecture—clean interfaces, deterministic workflows, safety boundaries and extensibility—rather than implementing every future integration or optimisation.
