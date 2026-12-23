# Agentic AI Workforce Platform

AI agents that answer questions from a company's data, fix issues in its code, and connect the two, with people in control of risky actions.

**Status: Phases 1 and 2 are built. People can register, set up an organization, invite teammates, and connect Claude, OpenAI or Gemini with their own keys and spending limits. Real AI calls have not been tested yet, and there are no AI agents yet.** To run it, see [CONTRIBUTING.md](CONTRIBUTING.md).

| Document | Covers |
| --- | --- |
| [Requirements](docs/product/MASTER_PRD.md) | Who it is for, first release, acceptance criteria |
| [Roadmap](docs/product/PRODUCT_ROADMAP.md) | Phases, Phase 1 tasks, blockers |
| [Decisions](docs/decisions/ARCHITECTURAL_DECISIONS.md) | Main choices and where they differ from the blueprint |
| [Architecture](docs/architecture/SYSTEM_ARCHITECTURE.md) | Modules, model gateway, safe SQL and code |
| [Agents and communication](docs/architecture/AGENT_COMMUNICATION.md) | Message and event formats, delegation limits |
| [Workflows](docs/architecture/WORKFLOW_ARCHITECTURE.md) | States, steps, recovery |
| [Database](docs/database/DATABASE_DESIGN.md) | Tested schema and entity diagram |
| [Security](docs/security/SECURITY_THREAT_MODEL.md) | Risk tiers, roles, threats |
| [API](docs/api/API_SPECIFICATION.md) | Endpoints and who may call them |
| [Web app](docs/design/UI_UX_SPECIFICATION.md) | Screens, language and visual rules |
| [Testing](docs/testing/TEST_STRATEGY.md) | What the tests prove |
| [Source blueprint](docs/product/SOURCE_BLUEPRINT.md) | The original brief, unchanged |

## Documents not written yet

The blueprint asks for 19 documents. Agent architecture is covered in Agents and communication. The rest are written when there is something real to describe:

- **Phase 3:** integration specification
- **Phases 5 and 6:** the detailed specification for each engine
- **Phase 10:** billing architecture
- **Phase 11:** deployment guide
