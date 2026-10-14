"""
Command-line interface for the local annotator agent.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agent.src.config import AgentConfig
from agent.src.worker import AgentWorker


def main() -> None:
    parser = argparse.ArgumentParser(description="NAS Data Annotation Local Agent CLI (v2.0.0)")
    subparsers = parser.add_subparsers(dest="command", help="Agent command to execute")

    # agent run
    subparsers.add_parser("run", help="Start background synchronization agent loop")

    # agent sync
    subparsers.add_parser("sync", help="Run a single pass of manifest sync and outbox flush")

    # agent status
    subparsers.add_parser("status", help="Display local agent, assignment, and outbox status")

    # agent launch
    subparsers.add_parser("launch", help="Prepare workspace and launch X-AnyLabeling")

    # agent declare-negative
    neg_parser = subparsers.add_parser(
        "declare-negative", help="Explicitly mark an image as BACKGROUND_NEGATIVE"
    )
    neg_parser.add_argument("item_id", type=int, help="Assignment item ID to declare as negative")

    args = parser.parse_args()

    config = AgentConfig.load()
    worker = AgentWorker(config)

    if args.command == "run":
        print(f"Starting NAS Data Annotation Agent for {config.username} on {config.hostname}...")
        worker.run_loop()

    elif args.command == "sync":
        print("Running one synchronization pass...")
        worker.step()
        print("Sync complete.")

    elif args.command == "status":
        print("=== NAS Annotation Local Agent Status ===")
        print(f"User:           {config.username}")
        print(f"Device Key:     {config.device_key}")
        print(f"Backend API:    {config.api_base_url}")
        print(f"Root Dir:       {config.root_dir}")
        print(f"Current Link:   {config.current_symlink}")

        manifest = worker.storage.get_manifest()
        if manifest:
            print(f"\nActive Assignment: #{manifest['assignment_id']} (Generation: {manifest['generation']})")
            print(f"Dataset:           {manifest['dataset_name']}")
            print(f"Items Count:       {len(manifest.get('items', []))}")
        else:
            print("\nActive Assignment: None")

        pending = worker.storage.get_pending_outbox_items(limit=10)
        print(f"Pending Outbox:    {len(pending)} item(s)")
        for it in pending:
            print(f"  - Item #{it['item_id']} | Status: {it['status']} | Disp: {it['disposition']}")

    elif args.command == "declare-negative":
        manifest = worker.storage.get_manifest()
        if not manifest:
            print("Error: No active assignment manifest found. Run 'agent sync' first.", file=sys.stderr)
            sys.exit(1)

        assignment_id = manifest["assignment_id"]
        generation = manifest["generation"]
        item_id = args.item_id

        idempotency_key = f"sub_{assignment_id}_{item_id}_gen{generation}_negative"
        worker.storage.enqueue_submission(
            assignment_id=assignment_id,
            item_id=item_id,
            generation=generation,
            disposition="BACKGROUND_NEGATIVE",
            json_payload=None,
            idempotency_key=idempotency_key,
        )
        print(f"Successfully enqueued BACKGROUND_NEGATIVE declaration for item #{item_id}.")
        print("Flushing outbox to central backend...")
        worker.flush_outbox()

    elif args.command == "launch":
        manifest = worker.storage.get_manifest()
        asgn_id = manifest["assignment_id"] if manifest else 1
        print(f"Preparing batch #{asgn_id:06d} at {config.current_symlink}...")
        worker.launcher.prepare_workspace_batch(asgn_id)
        print("Launching X-AnyLabeling...")
        proc = worker.launcher.launch_xanylabeling(config.xanylabeling_bin)
        if proc:
            print(f"X-AnyLabeling started (PID: {proc.pid}).")
        else:
            print(f"Notice: '{config.xanylabeling_bin}' not found on PATH or desktop session.")

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
