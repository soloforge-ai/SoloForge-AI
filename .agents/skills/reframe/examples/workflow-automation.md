# Example: Long-Running Workflow Automation

## User's plain-language problem
“I want a long-running task to stop safely and continue later from where it left off, even if the process or machine crashes.”

## Reframe directions to investigate
These are candidate terms to research, not pre-verified findings:
- Checkpointing
- Durable execution
- Workflow orchestration
- State persistence
- Idempotency
- Retry policy
- Resume semantics
- Event sourcing
- Saga pattern
- Exactly-once versus at-least-once processing

## What a good result should distinguish
- Saving progress snapshots versus persisting a durable workflow state.
- Restarting a whole task versus resuming from a safe boundary.
- Retrying an operation versus safely deduplicating its side effects.
- Process-level recovery versus distributed workflow recovery.
- At-least-once execution versus exactly-once effects.

## Hidden considerations to test
- Which state must survive a restart.
- Atomicity of checkpoint writes.
- Duplicate side effects after a crash.
- Version changes to workflow definitions and stored state.
- External API calls that succeed remotely but time out locally.
- Recovery observability and operator intervention.

## Success signal
The rewritten problem specifies durable state, checkpoint boundaries, replay and retry behavior, idempotency requirements, and recovery guarantees without assuming a particular orchestration framework.
