#################################################################################
# Eclipse Tractus-X - Tractus-X TestLab
#
# Copyright (c) 2026 Contributors to the Eclipse Foundation
#
# See the NOTICE file(s) distributed with this work for additional
# information regarding copyright ownership.
#
# This program and the accompanying materials are made available under the
# terms of the Apache License, Version 2.0 which is available at
# https://www.apache.org/licenses/LICENSE-2.0.
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND,
# either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.
#
# SPDX-License-Identifier: Apache-2.0
#################################################################################
## This code was partially generated using artificial intelligence (AI) (Tool: Claude Code, Model: Claude Opus 5.5).
## It was reviewed and tested by a human committer.

"""A wait the system under test never answered is a finding about it, not an engine fault.

The wait raised a bare ``RuntimeError`` when it ran out, and the runner
classifies any exception TestLab did not raise deliberately as an engine fault.
A participant whose product never negotiated the offer read
``ENGINE_FAULT (engine): Timed out after 120.0s waiting for GET /…`` and
concluded the Test Suite was broken. These hold the timeout on the SUT's side,
with its own code, and keep the one real engine fault of the step (no
``CallbackManager``) where it was.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock

import pytest

from tractusx_testlab.models import StepDefinition
from tractusx_testlab.models.runtime.results import ENGINE_FAULT_PREFIX, StepResult
from tractusx_testlab.player.execution._trace_events import step_data
from tractusx_testlab.player.execution.step_runner import run_step
from tractusx_testlab.server.callbacks import CallbackManager
from tractusx_testlab.server.inbound.run_scope import scoped
from tractusx_testlab.server.mock_registry import (
    clear_callback_manager,
    clear_mocks,
    set_callback_manager,
)
from tractusx_testlab.steps.mock.api import MockEndpointStep
from tractusx_testlab.steps.mock.wait import (
    MockCallTimeoutError,
    WaitForCallStep,
    WaitForDataplaneCallStep,
)

_PATH = "/puris-e2e/item-stock/$value"
_KEY = scoped("run-1", _PATH)
#: What a stored trace's reader (the Test Suite engine's report) parses out of the message.
_TIMED_OUT = re.compile(r"Timed out after ([\d.]+)\s*s waiting for (\S+) (\S+?)(?:;|$)")


@pytest.fixture()
def context(mock_context: MagicMock) -> MagicMock:
    mock_context.config.server_port = 8080
    mock_context.config.mock_public_url = None
    mock_context.job.job_id = "run-1"
    return mock_context


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    clear_mocks()
    yield
    clear_mocks()
    clear_callback_manager()


async def _mock(context: MagicMock) -> dict[str, Any]:
    output = await MockEndpointStep().invoke(
        {"path": _PATH, "method": "GET"}, context, StepDefinition(id="m", uses="mock/api")
    )
    return output.value["mock"]


async def _run(context: MagicMock, step: type[WaitForCallStep], **params: Any) -> StepResult:
    """Run the wait as the player does, through the runner that classifies its failure."""
    uses = (
        "mock/wait/dataplane/http_request"
        if step is WaitForDataplaneCallStep
        else "mock/wait/http_request"
    )
    definition = StepDefinition(id="wait", uses=uses)
    with_ = {"mock": await _mock(context), "timeout_s": 0.01, **params}
    return await run_step(step, definition, "t[execution:wait]", context, params=with_)


class TestATimeoutIsTheSystemUnderTests:
    @pytest.mark.asyncio
    async def test_the_runner_records_it_as_a_failure_of_the_sut(self, context: MagicMock) -> None:
        set_callback_manager(CallbackManager())

        result = await _run(context, WaitForCallStep)

        assert result.error is not None
        assert not result.error.startswith(ENGINE_FAULT_PREFIX)
        assert result.error_origin == "sut"
        assert result.error_code == "MOCK_CALL_TIMEOUT"
        assert result.error.startswith("The system under test did not call within 0.01 s.")

    @pytest.mark.asyncio
    async def test_the_trace_names_it_by_its_code_not_as_an_engine_fault(
        self, context: MagicMock
    ) -> None:
        set_callback_manager(CallbackManager())

        error = step_data(await _run(context, WaitForCallStep))["errors"][0]

        assert error["code"] == "MOCK_CALL_TIMEOUT"
        assert error["origin"] == "sut"
        assert error["context"] == {
            "expected": {"method": "GET", "path": _PATH},
            "timeout_s": 0.01,
            "refused_calls": 0,
        }

    @pytest.mark.asyncio
    async def test_the_message_still_carries_the_sentence_stored_traces_are_read_by(
        self, context: MagicMock
    ) -> None:
        set_callback_manager(CallbackManager())

        result = await _run(context, WaitForCallStep)

        match = _TIMED_OUT.search(result.error or "")
        assert match is not None
        assert match.groups() == ("0.01", "GET", _PATH)

    @pytest.mark.asyncio
    async def test_the_dataplane_wait_says_how_the_call_had_to_come(
        self, context: MagicMock
    ) -> None:
        set_callback_manager(CallbackManager())

        result = await _run(context, WaitForDataplaneCallStep, asset_id="puris-stock-run-1")

        assert result.error_origin == "sut"
        assert (
            "did not call through the engine connector's data plane "
            "(asset puris-stock-run-1) within 0.01 s" in (result.error or "")
        )

    @pytest.mark.asyncio
    async def test_calls_the_mock_refused_are_counted(self, context: MagicMock) -> None:
        manager = CallbackManager()
        set_callback_manager(manager)
        mock = await _mock(context)
        manager.refuse(_KEY, "GET")

        with pytest.raises(MockCallTimeoutError) as raised:
            await WaitForCallStep().invoke(
                {"mock": mock, "timeout_s": 0.01},
                context,
                StepDefinition(id="wait", uses="mock/wait/http_request"),
            )

        assert raised.value.diagnostics == {
            "expected": {"method": "GET", "path": _PATH},
            "timeout_s": 0.01,
            "refused_calls": 1,
        }
        assert "1 call(s) reached the mock without the key" in str(raised.value)


class TestARealEngineFaultStaysOne:
    @pytest.mark.asyncio
    async def test_a_wait_with_no_callback_manager_is_the_engines(self, context: MagicMock) -> None:
        mock = await _mock(context)
        clear_callback_manager()

        result = await run_step(
            WaitForCallStep,
            StepDefinition(id="wait", uses="mock/wait/http_request"),
            "t[execution:wait]",
            context,
            params={"mock": mock, "timeout_s": 0.01},
        )

        assert (result.error or "").startswith(ENGINE_FAULT_PREFIX)
        assert result.error_origin == "engine"
        assert step_data(result)["errors"][0]["code"] == "ENGINE_FAULT"
