from __future__ import annotations

import time
from typing import Any

import structlog

logger = structlog.get_logger("token_store")

MODEL_ID_MAP: dict[str, str] = {
  "Max": "019b24bb-5caf-71c3-b854-37d0c7086f21",
  "gemini-3.1-pro-preview": "019efd05-8389-792d-8b7f-c7edc29f0e62",
  "gemini-3.1-pro": "019fa6e0-ad90-762e-969d-cf1e17dea269",
  "gemini-3-pro": "019d502c-6bd3-7714-b1de-247f0e7aa9e1",
  "gemini-3.6-flash": "019f90b1-c0ac-71ce-b295-487f261bf0f4",
  "gpt-5.5-instant": "019e71ea-1e1d-740f-9c2d-dab5869ff108",
  "gemini-3-flash": "019de0fb-8644-7917-96d1-1c2dd4a25d4b",
  "claude-sonnet-4-6": "019c6d29-a30c-7e20-9bd0-6650af926623",
  "grok-4.20-beta-0309-reasoning": "019ce35b-20d0-7ff9-b788-19c010555fc5",
  "grok-4.20-multi-agent-beta-0309": "019ceb00-eef3-7df6-a025-00c9805ebd65",
  "kiteki": "019cddbe-a52e-720f-9398-0f40a2914b99",
  "gpt-5.4-no-system-prompt": "019cfd71-33d0-7fb1-96f3-16780c95966d",
  "kizen-beta": "019daede-d9ea-74fd-b121-853740b8f2a0",
  "qwen3.7-plus": "019e86fe-5125-74f6-a61d-e17146e786df",
  "gemini-3.5-flash-lite": "019f90b1-cae9-786a-91a2-f3ee4c6cbf61",
  "glm-5": "019c45d7-96f0-7d39-8143-9d57941b5523",
  "claude-sonnet-4-5-20250929-thinking-32k": "b0ea1407-2f92-4515-b9cc-b22a6d6c14f2",
  "dola-seed-2.0-pro-text": "019d2ac4-285d-7765-8296-d9a3aa2f2662",
  "claude-sonnet-4-5-20250929": "019a2d13-28a5-7205-908c-0a58de904617",
  "gpt-5.1-high": "019a8548-a2b1-70ce-b1be-eba096d41f58",
  "gpt-5.4-mini-high": "019d0397-20a6-7e01-8bc6-ec5df604696d",
  "gemini-2.5-pro-grounding-exp": "51a47cc6-5ef9-4ac7-a59c-4009230d7564",
  "gemini-2.5-pro": "0199f060-b306-7e1f-aeae-0ebb4e3f1122",
  "minimax-m3": "019ebdef-3c78-733a-af58-c68052ee00fb",
  "glm-4.7": "019becd0-af81-7883-a7ca-5c4a4e42ff7a",
  "gpt-5.1": "019a7ebf-0f3f-7518-8899-fca13e32d9dc",
  "gpt-5.2-high": "019bec66-03fe-7c18-8ee1-9c1414762f99",
  "gpt-5.2": "019bec65-0700-7279-911b-34e6aab53ad6",
  "qwen3-max-preview": "019b9784-470e-75b9-b2fb-f005d78972e1",
  "gpt-5-high": "983bc566-b783-4d28-b24c-3c8b08eb1086",
  "glm-5v-turbo": "019d4a09-9651-78cb-86ea-bb0fa5ec77f4",
  "kimi-k2.5-instant": "019cb680-bae8-70e8-aacd-31f21dce7461",
  "o3-2025-04-16": "cb0f1e24-e8e9-4745-aabc-b926ffde7475",
  "kimi-k2-thinking-turbo": "019a59bc-8bb8-7933-92eb-fe143770c211",
  "gpt-5-chat": "4b11c78c-08c8-461c-938e-5fc97d56a40d",
  "qwen3-max-2025-09-23": "98ad8b8b-12cd-46cd-98de-99edde7e03eb",
  "qwen3-235b-a22b-instruct-2507": "ee7cb86e-8601-4585-b1d0-7c7380f8f6f4",
  "kimi-k2-0711-preview": "7a3626fc-4e64-4c9e-821f-b449a4b43b6a",
  "kimi-k2-0905-preview": "b88e983b-9459-473d-8bf1-753932f1679a",
  "qwen3.5-122b-a10b": "019c9270-083e-72b7-9bb6-ef32fe092f51",
  "deep-octo": "019cf4e3-36a5-75a8-811d-1eaf867e3d0d",
  "mistral-large-3": "019acbac-df7c-73dc-9716-ebe040daaa4e",
  "qwen3-vl-235b-a22b-instruct": "716aa8ca-d729-427f-93ab-9579e4a13e98",
  "gpt-4.1-2025-04-14": "14e9311c-94d2-40c2-8c54-273947e208b0",
  "claude-haiku-4-5-20251001": "0199e8e9-01ed-73e0-96ba-cf43b286bf10",
  "gemini-2.5-flash": "0199f059-3877-7cfe-bc80-e01b1a4a83de",
  "mistral-medium-2508": "27035fb8-a25b-4ec9-8410-34be18328afd",
  "qwen3.5-27b": "019c9240-6a0f-704e-954a-0d1e3b1b660c",
  "qwen3-235b-a22b-no-thinking": "1a400d9a-f61c-4bc2-89b4-a9b7e77dff12",
  "gpt-5.4-nano-high": "019cfcdd-0bca-706f-92b5-a4c4cbd022d8",
  "longcat-flash-chat": "6fcbe051-f521-4dc7-8986-c429eb6191bf",
  "qwen3-next-80b-a3b-instruct": "351fe482-eb6c-4536-857b-909e16c0bf52",
  "claude-sonnet-4-20250514-thinking-32k": "4653dded-a46b-442a-a8fe-9bb9730e2453",
  "qwen3-235b-a22b-thinking-2507": "16b8e53a-cc7b-4608-a29a-20d4dac77cf2",
  "qwen3.5-flash": "019c9aff-e04b-746b-82bd-9c771362bcd9",
  "qwen3.5-35b-a3b": "019c9254-5c32-70d0-8877-afdfd3590e1d",
  "qwen3-vl-235b-a22b-thinking": "03c511f5-0d35-4751-aae6-24f918b0d49e",
  "hunyuan-vision-1.5-thinking": "6a3a1e04-050e-4cb4-9052-b9ac4bec0c38",
  "step-3.5-flash": "019d22bb-fcf5-7866-9c07-de74fe05c9cc",
  "micro-mango": "019ade1a-a918-79dd-9ef9-ba22f97c977d",
  "minimax-m2.5": "019c52a8-650a-7a55-b321-7fbc1c56588b",
  "o4-mini-2025-04-16": "f1102bbf-34ca-468f-a9fc-14bcf63f315b",
  "gpt-5-mini-high": "5fd3caa8-fe4c-41a5-a22c-0025b58f4b42",
  "claude-sonnet-4-20250514": "ac44dd10-0666-451c-b824-386ccfea7bcc",
  "qwen3-coder-480b-a35b-instruct": "af033cbd-ec6c-42cc-9afa-e227fc12efe8",
  "minimax-m2.1-preview": "019b4231-1994-75a1-8567-8cba308fba55",
  "qwen3-30b-a3b-instruct-2507": "a8d1d310-e485-4c50-8f27-4bff18292a99",
  "gpt-4.1-mini-2025-04-14": "6a5437a7-c786-467b-b701-17b0bc8c8231",
  "trinity-large": "019c6e9c-b7f1-774b-8674-b0a795a49d8b",
  "qwen3-235b-a22b": "2595a594-fa54-4299-97cd-2d7380d21c80",
  "trinity-large-thinking": "019d50aa-447d-74d6-8661-405b4b6de5de",
  "qwen3-next-80b-a3b-thinking": "73cf8705-98c8-4b75-8d04-e3746e1c1565",
  "gemma-3-27b-it": "789e245f-eafe-4c72-b563-d135e93988fc",
  "minimax-m1": "87e8d160-049e-4b4e-adc4-7f2511348539",
  "march26-chatbot1": "019cbb13-c727-76ef-ba21-4f3affc274c6",
  "gemini-2.0-flash-001": "7a55108b-b997-4cff-a72f-5aa83beee918",
  "intellect-3": "019aebfd-af0e-7f0c-8f0d-96c588e4cd3b",
  "gpt-oss-120b": "6ee9f901-17b5-4fbe-9cc2-13c16497c23b",
  "o3-mini": "c680645e-efac-4a81-b0af-da16902b2541",
  "mercury-2": "019cc65f-c1e3-7574-b332-898ab71c8211",
  "ling-flash-2.0": "71f96ca9-4cf8-4be7-bac2-2231613930a6",
  "minimax-m2": "019a27e0-e7d8-7b0b-877c-a2106c6eb87d",
  "gpt-5-nano-high": "2dc249b3-98da-44b4-8d1e-6666346a8012",
  "nova-2-lite": "019ae300-83b7-7717-a1e0-31accd1ff6fa",
  "qwq-32b": "885976d3-d178-48f5-a3f4-6e13e0718872",
  "qwen3-30b-a3b": "9a066f6a-7205-4325-8d0b-d81cc4b049c0",
  "ring-flash-2.0": "11ad4114-c868-4fed-b6e7-d535dc9c62f8",
  "gemma-3n-e4b-it": "896a3848-ae03-4651-963b-7d8f54b61ae8",
  "gpt-oss-20b": "ec3beb4b-7229-4232-bab9-670ee52dd711",
  "nvidia-nemotron-3-nano-30b-a3b-bf16": "019b0aa7-334a-78e8-b2a8-885f31f4fc0c",
  "mercury": "019a6f77-e20d-7c1d-a7cd-8bd926e7395d",
  "granite-4.1-8b": "019de522-c5eb-722f-a907-c79891cc6795",
  "ibm-granite-h-small": "4ddb69f5-391a-4f78-af92-7d7328c18ab1",
  "jebel_1": "019dc595-1a8e-7581-91bf-fa532e483a87",
  "scooter": "019df929-5b0c-7935-acf6-82fb0264ef9e",
  "jebel_2": "019dc595-4615-731e-a09a-5b3643a216a0",
  "ring-2.5-1t": "019c6e77-1b9f-7649-9136-43d07566c6c5",
  "kira-star": "019e0d72-cd11-7ca4-89e9-743a1df2a7dd",
  "segesta": "019e727a-1cca-7965-90c9-4ce5e27c8f13",
  "tetra-0429-1": "019ddf34-bf27-7df6-8cba-35ac93ccbe7f",
  "ember": "019ca598-ee91-746e-939f-16539b092010",
  "artemis_1": "019e003d-d328-7d7b-9023-9806449ba243",
  "artemis_2": "019e003d-f2b8-7a72-a164-429e9fef5a67",
  "rover": "019df929-7268-7b2e-8383-8e674ff98b3b",
  "tetra-0429-2": "019ddf34-fdee-7e14-bdba-d739a2226467",
  "tetra-0429-3": "019ddf35-3ac3-79a0-88c6-f3724e614513",
  "steed-0217": "019c6eda-f717-7497-bdbb-d2804ac23691",
  "may26-chatbot3": "019e46fa-b37c-74d1-9871-334a2429306f",
  "kiteki-beta": "019ddf1e-8098-7696-9f1b-71ced5c4b4a7",
  "tetra-0429-4": "019ddf35-769d-7c63-9590-6ac742c73da5",
  "tetra-0429-5": "019ddf35-be93-7d59-b054-7b7458ec0c03",
  "hofburg-1": "019d78d3-f33f-7325-a76b-7eb9bd4eeeea",
  "pulse": "019ca599-24b3-7204-8b62-e7286162888f",
  "mivan": "019e00ee-f6bf-7593-9f5b-d91757d47b21",
  "tetra-0429-6": "019ddf36-1896-70d5-b420-1cf8c2030749",
  "step-3.7-flash": "019e86af-b816-7d9e-8d9e-96bd3344731e",
  "maylynx-alpha": "019e3bb9-3b63-7173-a1ac-07d837b47478",
  "cloud-buddy": "019dc114-50a4-786e-a0e6-a4ebcd2c3d0c",
  "luxor": "019e2cbc-046f-714a-9aa4-1094caf7b571",
  "pisces-0309": "019cd3cd-1298-7604-80f0-a46b16f9add0",
  "pakson": "019ddf4c-1d0e-76e9-95b6-73e90db242da",
  "may-beta": "019e222c-36d0-76cb-bf4a-a41a2ae809ba",
  "ling-2.5-1t": "019c6e76-fbbc-7e92-b0ba-784c7ef3ad8b",
  "globe_2": "019d78f7-5e8d-7b01-94e3-65ed4918bd4d",
  "mizar-beta": "019e4b5f-7524-718e-a66e-f81324d2efea",
  "beacon-qdn9": "019e945e-3cb2-7b78-827c-d7e8996b36a7",
  "nova": "019fc0c5-380f-7f77-9534-265919ac79d2",
  "anonymous-1800": "019cfdfe-6e21-7d6f-bea9-88db022db730",
  "gemini-3.5-flash": "019e37c2-46ec-735c-bf5b-63f1c00ec573",
  "tibouchina-alpha": "019f9564-fcb7-7355-b50d-38b862285ec9",
  "tulip": "019fd851-acd6-7873-affd-57612842e5f5",
  "gpt-5-high-no-system-prompt": "0199c1d5-51b8-7ead-a0a8-3f59234682fa",
  "spider": "019e9139-f6f9-7f0d-9034-35f2af67cfe7",
  "mammoth-newt-0206": "019c4915-16ec-782c-abb2-4e4e73916394",
  "pisces-0226d": "019cd858-3983-7ef2-9e04-4727ebab8472",
  "hofburg_2": "019d7a65-02da-7d73-9011-4d12f2793e2b",
  "solar-open2": "019e8f83-e273-7b30-bb38-59a9eabe4b08",
  "pancetta": "019e913d-432b-7f79-b731-a24e15c928e9",
  "victoria": "019ead72-6504-7d5d-83e7-489a976ad367",
  "pisces-0318-vision": "019d0303-d7ed-774d-a922-3115d4516e76",
  "myrion": "019ead28-2f2a-7e96-b8ed-0634db4f5218",
  "june-alpha": "019ec1cf-2098-75f8-878d-445c891885d9",
  "tianyi": "019ead72-680c-7f90-a050-e604badeeeeb",
  "maymo-beta": "019e6b7c-1c92-7e37-954a-54359c70e313",
  "maymo-alpha": "019e6b7b-773e-7e38-91cb-83a38d6ca0d1",
  "pisces-0309-vision": "019ce30b-a961-74f2-8ae1-3ac099e756f8",
  "hcx-lm-arena": "019e8a71-7a4f-7b87-9c22-0f1969e4c46b",
  "blue-forge": "019d980d-4207-732c-b110-5a6587c1790d",
  "anonymous-1111": "019aa97e-7b68-7c21-add9-b17edc20ff02",
  "rijks": "019e6c81-9a02-7a1c-80cc-482b7ca05ae2",
  "grok-4.3": "019de22d-1445-7296-9c88-a5877bc66ef8",
  "spark": "019d22e0-956a-7921-aa6f-67c696c698cf",
  "tetragonia-alpha": "019fbc0b-e1f4-7c92-99f9-47edac0db1f0",
  "saga-decima": "019f4828-2b10-75cd-bc28-904129c5148c",
  "pisces-0309b": "019cdd8e-4c55-74c1-ab6a-77d38e9275a0",
  "hofburg_3": "019d7b55-1220-764e-8a5a-5e177d5c8181",
  "leepwal": "9af435c8-1f53-4b78-a400-c1f5e9fe09b0",
  "blackhawk": "019a33c6-e248-7091-94c0-af68f29390b8",
  "miles": "019f6194-d096-7164-bfbe-714bc56bc95c",
  "hearth": "019d22e0-5ffe-776a-811c-f44d1c20918c",
  "grok-4.3-high": "019e95a6-4bb9-7eed-917d-5e1a551e9140",
  "tragopogon-alpha": "019fbc0c-34dd-752f-b66e-6e94a61e78a6",
  "happy-friday-testing-1": "019db1aa-0f8d-78bf-9d9d-d02dd20c94ca",
  "marcus": "019f4ce8-a267-7e1d-aef7-cc3af4ae4fab",
  "scorch": "019d55f6-138e-78d3-a831-c338940f1836",
  "beluga-0311-1": "019d06ba-bd13-75bb-b5ee-2ed495c57756",
  "august26-chatbot1": "019fde64-4042-75ce-955d-90f16327afe2",
  "monster": "0304b4de-e544-48d4-8490-ad9123bc26e3",
  "dola-seed-2.0-pro-vision": "019d2ac4-713c-7ea3-baac-26b313dda937",
  "deepseek-v4-flash-internal-test-v2": "01a00197-e3fe-7965-9978-b4e35974daf4",
  "dahlia-vlm-4": "01a001fe-1f00-7067-ad86-6dfb85fc52a6",
  "monterey": "d8444b25-e302-4d3b-8561-7ded087ee03c",
  "february26-chatbot4": "019c9719-4d29-7e78-95ed-2cb3319494d1",
  "whisperfall": "019a7b93-af36-7f06-bb46-2b6b0548fc93",
  "neon": "019a842c-7e62-725a-8a2a-f76f5ec786dd",
  "anonymous-1835": "019d82b0-4993-79d9-a6fd-e46121a86029",
  "cpqiang": "01a00244-b03e-79ea-884a-eba0137bc8f6",
  "mammoth-newt-0226": "019cbb43-193c-770a-8e59-155f72b84e44",
  "redwood": "6c98ce8c-41d1-42cd-b2e3-292c6519add5",
  "viper": "019a6c82-2ead-7475-8612-55dabba11c31",
  "anonymous-1825": "019d412c-1425-7e7f-afde-48f0957ae525",
  "frickin-router-2-electric-boogaloo": "019fd42d-6cc3-745d-893c-c88350a790fd",
  "nightride-on": "48fe3167-5680-4903-9ab5-2f0b9dc05815",
  "ring-1t": "019a19ad-a47e-7828-aa1f-5c7f2c4f65fe",
  "nightride-on-v2": "c822ec98-38e9-4e43-a434-982eb534824f",
  "zephyr": "019c9af7-7985-7508-8dc9-0795652c421f",
  "marlowe": "019f54c6-932d-7fe6-b995-2a530549e70f",
  "pisces-0318-text": "019d0303-4f28-718c-bf82-e0965659bbcc",
  "july26-chatbot2": "019f9618-9d9d-7f31-a059-53ea168b642b",
  "pisces-0309c": "019ce84b-7f93-7ae5-9ef5-cec6ea41c4a6",
  "mirei": "019effd6-c9a3-7da0-852d-8068b1fbdd5f",
  "yivon-beta": "019d3529-e393-7324-a575-79b765c45e8a",
  "atlas": "019d352a-1430-7c87-933e-16be2e3c8fbc",
  "vortex": "019c9af8-5ed9-7cbc-831b-c485e8fe977b",
  "tikal": "019e77c1-b9d8-71e6-bee3-7474513776e0",
  "bronze": "019e77c5-4e97-7512-9670-89a15b94185a",
  "march26-chatbot2": "019d449a-2ac9-72f8-9e00-16ed16121325",
  "march26-chatbot3": "019d449a-8ba5-7279-af36-6ebe6b11fc0e",
  "karyu": "019d5975-ed63-765e-8411-a2fe506b12a4",
  "botbot2": "019d926e-7d01-7f5a-9ebd-cbaef6df34d8",
  "orion": "019d44e9-d934-701b-b936-10932c4fc0d2",
  "pisces-0320": "019d0cda-e268-7081-a68a-0bfb9e995ad7",
  "duomo-1-hero": "019d45cf-a650-7bc4-bc44-f6e26c892ced",
  "dahlia-vlm-3": "019ffc93-6eec-74db-9ead-9542bb188987",
  "anonymous-1218": "019b5da6-19e7-7dcd-8387-e6bac5d6145e",
  "zeylu-alpha": "019cefb0-5816-7237-bbd4-7e2e180936a0",
  "zeylu-beta": "019cefb0-9813-72c9-934a-47ae122b0c52",
  "clawl": "019cf247-984e-72e6-93d6-ee4d0d7c8ee1",
  "ernie-exp-251024": "019a184d-efba-7743-979a-324e949aa1c4",
  "minicpm-sala": "019d932e-b539-7213-b395-bfd046a6db82",
  "anonymous-1221": "019b5da7-c6eb-73f2-b228-0c1e8e1c77ce",
  "u2-preview": "019e3d70-aa81-7f4d-ac56-b08c0b7609a0",
  "vierra": "019c4dd1-1582-711c-813c-459afb6000b7",
  "rotten-apple": "019c4dd1-53d2-75ba-bfd2-2da534f9d338",
  "pisces-0309d": "019cfcb2-499b-70d6-bce7-082a93e83cfe",
  "stephen-v2": "39b185cb-aba9-4232-99ea-074883a5ccd4",
  "yotta-nexus": "019d938b-22e5-761d-a314-2adbb1f8b0a5",
  "queen-bee": "019be747-2da8-760b-a811-1ac9442106d0",
  "EB45-vision": "638fb8b8-1037-4ee5-bfba-333392575a5d",
  "pisces-llm-0130": "019c0d66-8d57-74e4-b680-0003cb600b70",
  "february26-chatbot2": "019c59c3-0e69-713f-9afe-20f5b3b1e0df",
  "february26-chatbot3": "019c59c3-2a2d-73a3-85aa-355a6ac568a8",
  "clinkz": "019c59c3-4fd1-753a-984f-10791bd955e5",
  "velo": "019c6255-9621-78ab-8ea5-391eb7af9b75",
  "dola-seed-2.0-preview-text": "019c6453-8727-7186-9523-e130170d2fb9",
  "kiwi-do": "019b80de-be75-7165-9b85-438eb7d021ff",
  "EB45-turbo": "e9dd5a96-c066-48b0-869f-eb762030b5ed",
  "raptor-1.8-0120": "019be171-20f6-7c7d-a31e-60fc4b90ee78",
  "uros": "019eae29-05cf-7df1-9aef-f9c0c4953a0b",
  "cosmic-clotho": "019eaec5-64d0-788c-9533-8850d77453b0",
  "comet": "019f47d0-b382-73c1-bc4a-92d9d51524b5",
  "stephen-vision-csfix": "e3c9ea42-5f42-496b-bc80-c7e8ee5653cc",
  "raptor-1123": "019ab9ad-caac-78f4-8007-bf0e082771d0",
  "raptor-1124": "019ab9ad-d128-7858-8745-6da5936ccb5e",
  "step-3-mini-2511": "019b287d-9ffc-7ce4-95be-d93929cdd94f",
  "mimera": "019e746c-9884-716b-81a4-45957ae22fb9",
  "ernie-exp-vl-251016": "0199eb70-db25-73ea-b944-f18fe0c3c0cd",
  "happy-friday-testing-2": "019dc09e-756d-74cd-92ab-ff6e7d71b6b8",
  "ling-1t": "0199edd2-88be-76b8-9aaa-5fc6b9c53503",
  "sunshine-ai": "019a3e64-eae6-7178-a9ae-2894c25ada46",
  "kimi-k2.6": "019dac5a-88e0-7477-b100-336eaf25c4b6",
  "ernie-exp-251025": "019a1dce-b0d7-75cc-8742-997a0639f061",
  "ernie-exp-251023": "019a19ad-8f50-7282-8cb9-5e49b9052aff",
  "flying-octopus": "0199de70-e6ad-7276-9020-a7502bed99ad",
  "ernie-exp-251026": "019a26b4-2540-7a7d-96bf-b6b377e8d1ec",
  "ernie-exp-251027": "019a26b4-2a20-7864-b1f7-d471ec1f4e3f",
  "ling-1t-1031": "019aa3fb-ec59-7b49-af33-57d0981509e0",
  "morian": "019ed9a9-eba7-7d5e-ac9f-eeb98bf5065b",
  "april26-chatbot1": "019d6f03-0a09-72d7-9f40-8d99454e68a0",
  "april26-chatbot2": "019d6f03-4632-772e-97cb-debfa5452860",
  "dahlia-vlm-1-sogi": "019fedf7-99bd-75b8-9ac4-da389731c075",
  "hofburg_4": "019d97b9-605a-7251-b5a3-559118c38cc0",
  "qwen3-max-2025-10-30": "019a3aeb-371d-7474-a1b7-b8f4207a9a2c",
  "hofburg_5": "019d97b9-8b6c-7beb-957b-4cf7eb645a91",
  "maelox": "019e83e2-3591-7996-a42d-c0df88dc127e",
  "apex-atlas": "019d97d0-c5ab-7016-a9d9-9484cccb45a2",
  "tithonia-alpha": "019f8164-ac9d-7e88-9499-cf55e3a3a24a",
  "anonymous-1815": "019d0dd2-89e1-794c-a124-d06aff5c354d",
  "moryn": "019df8ec-2d44-79d8-a629-d518b48e7d09",
  "may26-chatbot4-public": "019e8ea8-2052-7f2e-b1b6-59bd94be5203",
  "july26-agentbot1-latv": "019f4423-4a1e-7451-837b-c7b27e54b5ac",
  "pteronura": "019d2cd2-dd83-75ab-a421-d0ba2e22b1e3",
  "tulip-alpha": "019f6bf4-028b-74d2-b636-664a439236dd",
  "fiddle": "019e8be4-3001-7fa4-a2a3-9f0a9f41a92b",
  "tuberose-alpha": "019f6bfa-d399-7eb9-91f4-07eff8dbcd6d",
  "kivine": "019f62a7-38e8-7947-86f1-ee05b3a91b86",
  "trillium-alpha": "019f6c05-9c76-748d-8498-50de3a88d665",
  "v1-category-router-quality": "019f8683-6b93-799a-8239-2203c850b4e9",
  "significant-otter": "019d2cd3-2641-7628-94bd-67ecb0a7134e",
  "theaceae-alpha": "019f3f45-560e-7346-97ea-acd4fa6c7c3b",
  "thyme-alpha": "019f5c35-4f79-75a7-a324-b520b2229a02",
  "v1-trained-policy-router-cost-saver": "019f86ff-202f-7d8b-8d5a-599a371db984",
  "delphi": "019e8afb-f7ca-7df1-9fd3-5b147c216c40",
  "july26-chatbot1": "019f1f40-8ff2-787e-af74-cf80b7fff9f2",
  "tetra-0505-1": "019dfa7d-930c-75ab-9f8c-740dbf7ac5ec",
  "tetra-0505-2": "019dfa7d-cd37-78c1-a662-608b631633e1",
  "thymelaeaceae-alpha": "019f3d8c-862f-7e2a-a947-7e49d12c3826",
  "grok-4.6": "019ff69d-0234-7d00-a218-8fefcc9b7a9d",
  "astral-lachesis": "019eaedd-debf-7f60-825e-4bf50a658334",
  "thelypteridaceae-alpha": "019f3d8c-fbe1-729f-9eb4-3cebbea636b3",
  "steed-0611": "019ebd82-53e4-7e82-82f8-c9b6bba77067",
  "celestial-atropos": "019eaefc-515d-7a70-8f99-a8e1cd8ff072",
  "junemo-alpha": "019f04a5-9042-7f86-93c7-2076834f8498",
  "deepseek-v4-pro-max": "019ff726-084a-7050-8e72-484f784786e6",
  "ling-3.0-flash": "019faa2e-92fe-7f7c-a459-e0295ba13250",
  "deepseek-v4-pro": "019e2dc2-0e07-7772-a3e3-8db3790f4d1c",
  "march26-chatbot1-public": "019cd9e3-c3ff-7225-92f2-c392259b1fbe",
  "april26-chatbot3": "019dd1e6-05cc-70f3-9900-b604b1edfa46",
  "qwen3.6-plus": "019d50a9-ff12-7beb-b423-0b4904415f39",
  "gs-b1-4096-s200": "019feeec-8dd9-70c5-ad82-bf03f453ceed",
  "miyami": "019de42c-5c72-7c36-8b55-6abafffbb8ae",
  "tamarisk-alpha": "019fef13-1283-7c13-acc0-0ef525444771",
  "gs-b1-4096-s250": "019feeec-d857-7751-abe4-372d48387bfb",
  "olympia": "019e5acc-3609-71e5-b91b-cc19547d059a",
  "petra": "019e5ae4-07f0-792b-a84a-fad923d17fe5",
  "momoda-alpha": "019e5aa9-e445-79be-ab27-b53c74630ed2",
  "momoda-beta": "019e5aa9-e142-75b4-bc81-5d3b1d01e36b",
  "gs-b1-2048-s300": "019feeed-3158-7653-83cc-57894011b24f",
  "gs-b1-2048-s100": "019feeed-868a-70f1-a129-01b5ad81038d",
  "onyx-v1-3": "019f8c85-b8d9-7676-a3b7-8a84f58be132",
  "v1-category-router-cost-saver": "019f8cb2-237f-7a4a-966b-9fc3f957c3ac",
  "minimax-m2.7": "019e2dc2-c89a-7c0d-88e8-10f1a0baeeca",
  "luxor-alt": "019e2dfe-8104-7738-b35c-37f8a3ae5cae",
  "kimi-k3": "019faec3-b3a8-7871-9059-8eea66f9f279",
  "thelymitra-alpha": "019fb3af-6854-7202-83b2-7d7de440e7fa",
  "deepseek-v4-flash-thinking": "019fb6fe-2a83-72ba-9d88-d221d780bae8",
  "mymodel-v2-6-4wld": "019e9956-3b90-70aa-8fb5-8ab4cd1aa2c0",
  "glm-5.2": "019faec4-4a81-765c-832f-9b2d909acee3",
  "kizen-alpha": "019daede-adf8-7f17-8545-d840f387a75c",
  "rc3-vscmodeld-s110-sgl": "019e760e-7bcc-7c85-857c-74e62d5abb8b",
  "deepseek-v4-flash": "019fb6fe-2537-75d5-97e7-0b383f3c9ce5",
  "kimi-k2.7-code": "019ebd5b-a6ed-7e66-89e9-1143d106e0e6",
  "may26-chatbot4": "019e70a5-6aa9-7b01-9095-a5e123c44087",
  "xanadu": "019fc399-9c11-7a47-9751-0d832b169a6a",
  "brooklyn": "019fc39a-2d91-7783-a8a6-d1644fa245b2",
  "frickin-router": "019f9224-2341-7f82-9e50-e340fa51770c",
  "inkling-small-rc-1": "019f924c-461c-7bcb-a62a-ebe9cc637cdb",
  "inkling-small-rc-2-5": "019f91c3-e947-7e5c-867d-f0ff8b572558",
  "chickadee": "019e27a8-6c30-7dcc-bd39-4b629dd851eb",
  "soren": "019ee221-dfec-79d6-955a-9cf48230a9e3",
  "torin": "019ee222-2bd1-7d34-b5b5-14ea1a45974f",
  "varga": "019ee222-6868-7c3c-917b-973c1eafe164",
  "vis": "019f1a5e-f7a2-79ec-b674-a2c8dba2f42e",
  "coolers": "019de20c-ef1d-7b13-b8ee-087313ce197a",
  "cooler": "019de20d-3bea-7007-a983-1ad49c0a44c8",
  "blankies": "019de20d-8b9e-71ca-932c-e6b07d15cb55",
  "mekai": "019df3e8-18e8-761a-8eeb-6c9f7f8f8114",
  "may26-chatbot1": "019de9ad-7752-7bbb-a5d3-dd64400fb106",
  "fusion": "019ed692-9f19-7799-aafb-64096f12d6fd",
  "glm-5.1": "019d5e8d-d53e-75f3-bcf5-815ae0cf202a",
  "gemma-4-31b-it": "019e6833-facb-72cf-8702-4c481b7dd74e",
  "mimo-v2.5-pro": "019db650-909d-7dec-8711-1907d7233cd4",
  "hy3": "019f685a-7be6-7d81-8a53-17151295a453",
  "tetra-0507-1": "019e04c9-ed3a-711d-b9e9-dee25ad7c177",
  "steed-0507": "019e03bf-546c-7b6f-9db4-ec6c6660cbef",
  "tetra-0507-4": "019e04cc-7faa-776c-b888-dd396d13a42c",
  "tetra-0507-2": "019e04cc-9017-749b-a27e-ef792f76819e",
  "tetra-0507-5": "019e04cc-9755-7277-94fc-d6fd4830028f",
  "tetra-0507-3": "019e04cc-b8ff-7610-9cbd-889dce21ac93",
  "artemis_3": "019e14a0-531b-76c5-a02d-0cff373a6dec",
  "artemis_4": "019e14b1-fc7f-7c2f-b24e-ffc034fd4814",
  "dark-matter": "019e460b-fd6e-74b4-9238-523e6ca3899c",
  "mylen": "019dfdf4-ce8c-7953-817a-0c436b733fe7",
  "thunbergia-alpha": "019fa72b-193c-79c9-9fbf-e30fb6a5bb49",
  "maelis": "019e6524-079a-75dd-9983-9a2509fd7a6d",
  "gemini-3-flash (thinking-minimal)": "019b5265-8405-799e-87af-199dc9f4ad4a",
  "qwen-vl-max-2025-08-13": "6fe1ec40-3219-4c33-b3e7-0e65658b4194",
  "pergamon": "019fb96c-0bb4-7b12-8b0d-09bb43bb8045",
  "may26-chatbot2": "019e1d96-9710-760d-8299-1acaebc9e6c5",
  "anonymous-1840": "019fafa7-51cf-795c-a2b0-caf0437a14b2",
  "amazon.nova-pro-v1:0": "a14546b5-d78d-4cf6-bb61-ab5b8510a9d6",
  "deepseek-v4-flash-dlp-test": "019ed7ef-eb0a-76f2-b7c6-99ef1c470a60",
  "onyx-v1-4": "019fb542-0691-7552-89b9-198fbe5da905",
  "glassy_lagoon": "019f06ba-4a61-799a-b1cc-f049e8669ea4",
  "middlemist": "01a0041a-d95f-713e-b2de-2fc2a64f798a",
  "torenia-alpha": "019f71b3-1332-7397-a8b2-5a9f6170fb0b",
  "v0-category-router-cost-saver-taxo": "019efc13-834e-7b24-b447-69b2a11ceb07",
  "ray": "019f1b5f-d486-7ff8-a76e-1372e143276a",
  "emerald_lagoon": "019eb870-94d9-7644-9d7a-88a0422f6134",
  "mayura": "019efac9-358d-7344-93e2-9f17a79de652",
  "v0-category-router-cost-saver": "019efc13-b03d-762d-ad94-071053e854be",
  "inkling-small-medium": "019fba3e-b802-72fd-8c5a-3d54e97a12b2",
  "may-alpha": "019e271b-447e-7a6e-bcb7-c7f982b130b2",
  "v0-category-router-quality": "019efc13-fab5-7872-9f80-c377f35af701",
  "qwen3-vl-8b-thinking": "0199e3d1-a308-77b9-a650-41453e8ef2fb",
  "luna-hope": "019dfec2-612d-7c11-b54f-5236d830213d",
  "mira-sky": "019dfec2-6d88-77ba-b822-230ecbf14c56",
  "v0-trained-policy-router-quality": "019efc14-461f-7801-8e34-5c20af165795",
  "mistral-medium-3.5": "019f30a4-044d-7a14-9d3b-2e7299159e36",
  "solstica": "019f7143-0fea-7507-bb5e-2503df131bbe",
  "ephesus": "019f7161-93fc-7b50-aca5-2e56c8240262",
  "router-smoke-test": "019f716f-65d4-70fd-8d79-a4846b1fe765",
  "deepseek-v4-flash-max-20260731": "019fb95f-214d-79ba-bf8c-2b1749f1feca",
  "solar-pro4": "019fd787-0b16-7d0d-b878-47ec0fb8aee9",
  "longcat-2.0": "019f3a0a-bd19-7b19-9eed-a98453759b48",
  "v0-trained-policy-router-cost-saver": "019efc14-6517-7d95-b59e-8f110f465a45",
  "qwen3-vl-8b-instruct": "0199e3d1-a713-7de2-a5dd-a1583cad9532",
  "deepseek-v4-pro-high": "019ff724-a6da-7a59-89bb-c2a12e6d3c88",
  "gemini-3.5-flash-high": "019f406f-fc33-7b9d-9571-7b8443bc7ca0",
  "qwen3-max-2025-09-26": "ac31e980-8bf1-4637-adba-cf9ffa8b6343",
  "kimi-k2.5": "019d308f-e3c0-72e5-b819-f51d807653df",
  "qwen3.5-397b-a17b": "019c6918-1d2a-7e3f-88ec-ada000b6ab16",
  "claude-sonnet-5": "019f19f2-41f1-7c6d-9891-48d02fd9952c",
  "inkling-small": "019fb49a-925f-7b4d-b89a-66ef7de2116d",
  "deepseek-v4-flash-low": "019fb9c5-21ca-72b6-9c3d-1a4354d36dca",
  "gpt-5-high-new-system-prompt": "19ad5f04-38c6-48ae-b826-f7d5bbfd79f7",
  "gemini-3.1-flash-lite": "019f408a-186c-7f3a-9595-4e079e42a613",
  "grok-4.5": "019ff324-39bd-7a1c-877a-e28367da20ab",
  "inkling-low": "019f722d-ec5a-735e-bd31-51ee14c6af17",
  "deepseek-v4-pro-low": "019ff723-7de4-7e71-b96a-846ef6a8b4c6",
  "inkling-medium": "019f722d-f655-7a00-8eb3-24d9be72a104",
  "melyora": "019e128d-bc7d-744c-8854-67a38b15b3a1",
  "gemini-3.5-pro": "019fb6ba-031f-7e6b-ac0b-33dc6569bbc4",
  "minimax-m2-preview": "019a17b5-5e1e-7df6-9e1a-6c4338f8b6ff",
  "dahlia-vlm-2": "019ff2c1-f19f-78f3-a212-4d7a83e1e2ea",
  "qwen3.6-27b": "019dc239-99a2-7747-9042-d1c47c8a3c24",
  "qwen3-max-thinking": "019c1b89-cd55-7d2f-8a69-4da2372dbc41",
  "mimo-v2.5": "019db651-bd2f-7d80-ab12-d69c6bb623df",
  "qwen3.7-max": "019e6534-c9b7-7531-91f7-8d6ab180e67d",
  "inkling-small-low": "019fba3f-d28c-7a06-a63f-871290dca150",
  "qwen3-omni-flash": "0199c9dc-e157-7458-bd49-5942363be215",
  "gpt-5-medium": "019a0ec1-e54d-7354-be40-62fb6f0e5d43",
  "gpt-5.3-codex": "019cc0bf-aeb3-7a0f-9982-dab440effef3",
  "gpt-5.1-medium": "019a95f0-02c7-7f62-a820-c809f767a222",
  "qwen3.5-122b-a10b-code": "019c9270-c586-73c6-b2d9-673d5ec2e1d4",
  "qwen3.5-27b-code": "019c9241-3e5a-7ab0-8c94-5d3b7c6dafad",
  "laguna-m.1-v2": "019e6b66-c122-7556-a8c9-c42ade3ac335",
  "gpt-5.2-codex": "019bbe75-406e-73de-8eeb-b2a60457cdf6",
  "gpt-5.1-codex": "019a84e2-e1b7-718b-8b8d-589079121b9b",
  "qwen3.5-35b-a3b-code": "019c9254-fda3-7824-bcf3-b4bac91bc094",
  "gpt-5.1-codex-mini": "019a84e2-e6bd-7123-a5f6-626d1766d4f2",
  "devstral-2": "019be7bf-bd7e-74d3-97ee-674fe4d9d8a9",
  "devstral-medium-2507": "019a6a30-cd7d-7431-8c4a-7be88deebf43",
  "gallant": "019d561b-6cfc-720b-b986-dbd56eb25732",
  "vero-noesis": "019dda8f-d4c4-7466-9093-5094edee586d",
  "kartoffeln": "019de6ed-097f-7b47-8093-37e3f4a49f43",
  "dove": "019c8e68-2623-7228-bdfd-0284ed5144be",
  "robin": "019abd9a-f6ff-7081-8bdb-ff0a352dc601",
  "dart-frog-0206": "019c490c-bf30-7a8c-9eba-479f3710f261",
  "vulcan": "019d561b-9c05-7a00-a729-e606dac1c4df",
  "kiravel": "019e2230-4a6d-7d5f-b066-d081ed2c08d2",
  "robin-high": "019ac30c-70ce-72af-b6e9-cfbc52d46c19",
  "immortal": "019fc557-d5e3-7f1a-a5db-0c2dc18062f7",
  "kymir": "019e3bbb-ef47-761f-a297-dd85b6280e6f",
  "colossus": "019fcaa1-b52e-7d28-bddd-8a63da46f749",
  "kyros-alpha": "019f23d7-c852-7600-9c5d-8e5b6142f11a",
  "lucario": "019e775f-3948-7eb9-8da1-8ea96cdafac0",
  "eevee": "019e775f-8d08-7cea-b6e2-01c3c5d05102",
  "hunyuan-hy3-preview": "019efac9-375a-7a26-a92b-c139232b5479",
  "jester": "019cdb71-ad5f-7caa-af3e-a705555e0937",
  "next-mind": "019ed208-590b-7833-8e0e-e5de170c0d4c",
  "juniper": "019d3c9d-31cb-7261-89a4-bf352c152d31",
  "external-lw-v4-cd1-20260624": "019f23ec-ee62-7069-9561-d6c8d5e60d1a",
  "kyros-beta": "019f24cd-6d9a-7eec-9909-7a0146c539bf",
  "tabebuia-alpha": "019f4cfb-c24c-7aa3-9d57-c3737f6856bc",
  "rc6-vlm-3dtm": "019f3a73-0fc8-7176-9e45-0d86b9c7add2",
  "sphinx": "019d7b56-f238-7bf1-b228-43fa9ea330e9",
  "affogato": "01a00274-4de4-7aad-b237-3800aab3dedd",
  "star-drift": "019c6553-77c6-7363-966a-e4292cdcaabc",
  "emu": "019d2cf9-a55b-7d78-abe0-f4d5dc87a3b7",
  "pepper": "019d3341-6887-7ce2-ab74-756d752ef380",
  "gpt-5.4": "019cc0bc-4474-79fa-89f7-1923dea80521",
  "kiwire": "019da1dc-d2f8-758b-a1d7-9f82cbae77f0",
  "gpt-5.4-medium": "019cc0bc-202f-76cb-9767-01687018a6b7",
  "spire": "019cf062-9465-71de-9bb5-19ead2a9fc2d",
  "zorik": "019d6e0b-72a1-7fed-9395-17622781e7e2",
  "alligator": "019c00e2-8c86-7a1f-8712-35979d27027c",
  "gpt-5.4-high": "019cc0bb-f834-7162-a5c1-05c623b89c20",
  "kayla": "019f47d9-4e0e-7e87-b1d7-de7c46849049",
  "roaring_waters_1": "019e5151-2eb3-7713-899c-cc64bf34e828",
  "roaring_waters_2": "019e5151-c63e-72a4-8f7c-0421778c3a29",
  "badger": "019c2258-b6d1-7a61-890f-5f3f11e7c3b1",
  "pine": "019c48f7-653b-74c2-9036-d2e2f321ca46",
  "chipmunk": "019c4901-a133-75a6-bf06-0e6eba27b195",
  "priya": "019f7967-a6a0-75c3-9a1a-f676af2305d6",
  "espresso": "019f3d65-9035-7ea9-a9f5-a6c857055647",
  "mewtwo": "019f6c14-5b0d-7e41-9ba4-c27490082718",
  "ext-agents-v4-20260625": "019f050e-8092-73bb-a312-196ba85cdf77",
  "external-agentsv4-540-0706": "019f39ad-94c0-7ed9-90f6-f5fc8f9cc8c9",
  "metagross": "019ea0c9-c2f2-7bb2-b3bd-084bd27d0e77",
  "riolu": "019ea0ca-bccb-79ae-85ae-ac3014038df2",
  "external-model-b-071026": "019f4fca-7441-7ff6-9a58-b310f02ae77b",
  "external-model-a-071026": "019f4fca-43ab-70d8-b99c-be04be9199f3",
  "external-model-c-071026": "019f4fca-51c6-71d7-9b6f-fb0771dea56b",
  "solar-pro-3": "019e0952-6f72-7cc8-b379-5daf72b6cddc",
  "external-lw-v4-20260624": "019f11fd-114f-7150-8508-413755e70469",
  "muse-spark": "019e2d5a-f53c-785f-b54e-2a1b1b1c4c80",
  "test": "01a0030b-1f8b-7a4e-9165-2d3fd17181dd",
  "kavel": "019df3d8-017b-7f1a-bd76-b1882d21654f",
  "qwen3.6-plus-preview": "019d4ec3-b69b-724b-9c43-4e7c6125dcbb",
  "nemos_reef": "019e8938-ba2b-7343-a9f2-38f736cf86fc",
  "groudon": "019ec9f6-5932-7156-aa54-8c913e29ac90",
  "kaleb": "019f75d9-4adb-777f-9e40-ffae2bca3b32",
  "korin": "019e36c3-691f-7ae8-b1eb-5db5435e29fe",
  "paisley": "019fc887-69e7-7308-a353-36da657fc18e",
  "delphi-alpha": "019f7758-45ea-79a4-9963-9b7c096e936e",
  "kiana": "019fe219-105a-7392-9098-379f0951580c",
  "kieran": "019f9378-8838-7d9e-96b7-49e7a1608b2c",
  "deepseek-v4-flash-0731-fireworks": "019fbb36-6f0e-7158-afe9-110a2567d9b1",
  "bulbasaur": "019fbfde-d013-7e0f-9c50-8774a2c99c26",
  "tillandsia-alpha": "019f94ca-f684-7009-bb6b-78b1544f22c4",
  "gpt-5.1-codex-max": "019aeb38-cc3b-7421-a472-0bfaaeace035",
  "grok-build-0.1": "019e872e-ae0b-7929-9315-a46b8042d1b0",
  "laguna-xs-2.1": "019f383c-727f-73cd-b1f6-5cf152447b6a",
  "qwen3.6-max-preview": "019dd7a4-f384-79f0-aa10-c91147438642",
  "seedream-5.0-pro": "019f42b5-8c52-7793-9be8-de35eecf7ea9",
  "uni-1.1": "019ed208-3556-7d81-b768-f124f370145b",
  "recraft-v4.1-utility-pro": "019e24be-1462-72f5-9d42-2b6a40b8b2f3",
  "flux-2-pro": "019b7541-5e4b-7ff7-a34b-b0255b6ca9aa",
  "seedream-4.5": "019b3943-7503-776f-9632-c3c5da0c39b7",
  "flux-2-dev": "019b478d-74ae-7d19-9a8f-6cfde89ab4ca",
  "seedream-5.0-lite": "019c9078-386f-7c92-99f3-97d5d6b0f239",
  "recraft-v4.1-pro": "019e24bc-ba1d-7809-baa9-cbde3b575acb",
  "qwen-image-2512": "019b8194-58e4-7975-ad6b-d966909a0eb8",
  "krea-2-medium": "019e8ebd-8102-7dd1-aedb-af5a0ab5f83b",
  "hidream-o1-image": "019e1cd7-5cc5-75d2-8b3e-275616dec624",
  "wan2.5-preview": "019a5050-1695-7b5d-b045-ba01ff08ec28",
  "wan2.5-t2i-preview": "019a5050-2875-78ed-ae3a-d9a51a438685",
  "gpt-image-1-high-fidelity": "69f90b32-01dc-43e1-8c48-bf494f8f4f38",
  "gpt-image-1": "6e855f13-55d7-4127-8656-9168a9f4dcc0",
  "recraft-v4": "019c6e76-a7c0-7b05-8dce-bbe3d52c8f4e",
  "krea-2-turbo": "019f049d-7de4-7fae-8237-1c2103b9e730",
  "krea-2-large": "019e8ebd-6cfb-7492-949c-a2c4a00301aa",
  "wan2.7-image-pro": "019db3f0-b024-7478-bd4d-55ea1ec1d421",
  "wan2.7-image": "019db3ef-f2e3-7508-b3bc-c2ba377804ea",
  "seedream-3": "d8771262-8248-4372-90d5-eb41910db034",
  "z-image": "019b4782-79d7-721c-a56c-6bb09bc3a437",
  "flux-1-kontext-max": "0633b1ef-289f-49d4-a834-3d475a25e46b",
  "flux-1-kontext-pro": "28a8f330-3554-448c-9f32-2c0a08ec6477",
  "ideogram-v3-quality": "73378be5-cdba-49e7-b3d0-027949871aa6",
  "photon": "e7c9fa2d-6f5d-40eb-8305-0980b11c7cab",
  "recraft-v3": "b88d5814-1d20-49cc-9eb6-e362f5851661",
  "lucid-origin": "5a3b3520-c87d-481f-953c-1364687b6e8f",
  "flux-1-kontext-dev": "eb90ae46-a73a-4f27-be8b-40f090592c9a",
  "harbor": "019dd7b9-334b-7b02-b57f-b54bc35931c8",
  "gpt-image-2 (medium)": "019f97d4-3422-7586-be3a-af75dc21f4bd",
  "thunder": "019dd7ba-5ea2-74ec-9488-c068b8e88b2d",
  "flow-state": "019d9f72-9c6e-7018-a695-6c5547165845",
  "citrus": "019c45d5-00a7-7c59-92e2-856f7e9f86b0",
  "habanero": "019e4b51-ce03-74b8-9df4-1bd1f9bf73c3",
  "spinosaurus": "019e866b-c95f-7cdd-811a-d64cd7cdf340",
  "flow-state-2": "019dd579-4fc3-76a7-8ed8-ef12d7f1a48d",
  "kelly": "019e527e-7f6a-793f-a88a-54e5f0c39292",
  "flow-state-3": "019dd579-7ee0-7ef9-9a01-2cc76f59b2a1",
  "hidream-o1-image-1.5": "019f16dd-8647-7061-9c27-24e2371f8c49",
  "nonnos-meatballs-open-weight": "019e76cf-0432-71eb-b148-d8407693e07e",
  "greenbean": "019e1ccf-1b4c-7248-9a4f-c0f7a86279b9",
  "waffle": "019cfdba-8650-74a0-af6f-1ff2ebbb64da",
  "flashfennel": "019e373c-3320-7295-ad71-d73cf7248b53",
  "itadori-sv1": "019e65cc-7873-78db-8e2d-5ceb655a02e9",
  "pebble-1": "019cb612-2486-7498-ab79-eb9dddfe3def",
  "phantom_brush": "019e86cd-d998-75d5-af3a-fa0c69ae4299",
  "pebble-2": "019cb612-06cc-73c0-9120-40cd75433322",
  "zen-bear-v3": "019f38c2-002d-7f0f-a391-db6df024b734",
  "luffa-v6": "019fcacb-37a9-7835-9896-743bd32a4b52",
  "auto-bear-v3": "019eb54c-803b-7e39-8c40-9e55021b531e",
  "optic-bear": "019eeaec-7b90-7755-a310-0dc1e8e352db",
  "anonymous-image-01": "019fce5c-0b81-77c5-be0d-34f43409f5d2",
  "hidream-e1.1": "32bff2df-00e6-409b-ad3f-bfbad87cc49f",
  "zen-bear-v5": "019f427a-a5a2-7004-8677-9dd2143e4e6a",
  "carillon": "019f1ea7-c386-7d77-b533-9a62a80c8e54",
  "fiddler": "019fddb2-32d1-718f-a423-001c9f4330d4",
  "gcps-fast": "019c5501-cf4a-7320-b1c0-407bfaf0a65a",
  "qwen-image-2.0": "019d287c-4906-7f9c-8b78-8a2a86cf00a5",
  "qwen-image-2.0-pro": "019d287b-b718-7daa-ad65-502596d0813d",
  "flashbrown-a": "019d69fe-b55c-7af8-94a2-199997d66666",
  "hunyuan-image-3.0-fal": "0199e980-d247-7dd3-9ca1-77092f126f05",
  "khong-bah-png": "019fde11-689c-7055-81ce-6b309d43e880",
  "zen-bear-v7": "019f61a4-f425-7ce9-b9c5-5da65857a910",
  "zen-bear-v8": "019f61a6-92a0-738e-ab7a-f2f071c1a3f9",
  "uni-1.1-max": "019ed208-69ca-7f3f-85ee-182d5f0ea08b",
  "silver_halide": "01a0022c-e5a8-7caf-a1c7-1fa103b63823",
  "soft-shell": "019d4002-95d4-7b0e-accb-0d0d2f263cc5",
  "flashbrown-b": "019d69fe-e309-7d4d-aa34-cd550fe3597f",
  "hairy-stone": "019f9600-6322-76e0-af58-cfd80ab9411f",
  "zen-bear-v2": "019e4bc1-ac3d-74f1-ac96-8d1358bca79a",
  "text-to-image-autoeval-test": "019e4bc1-ca09-75b8-8d6a-5a2b7e627a0f",
  "chives": "019cea29-dee1-72ca-8305-126c9da0ff9f",
  "fennel": "019df63c-2b82-7806-96d6-4aac698324b6",
  "super-cara": "019c0dbe-439d-7074-a477-be0a0ee43537",
  "frenchfry": "019db1cb-1bc1-774a-9bb2-376e74c0c97e",
  "sungod": "019bec2d-e92c-745d-ae46-c7166590237a",
  "super-gcp": "019c16b6-be54-7d49-b6fb-9e30892c2288",
  "zen-bear": "019e3ca2-4821-7ef9-af5a-f202338c29de",
  "shakshouka": "019db1cb-7b41-7da2-8672-7c62539ada22",
  "auto-bear-v7": "019f61ca-91a9-7db3-8911-5dab3de54f8a",
  "ellsworth": "019e4218-8a5b-7622-9b37-3d5d9effa3ba",
  "parasaurolophus": "019ec2f7-364e-74b7-bdc1-d3c920693ffc",
  "zen-bear-v11r": "019f8c08-0dfc-7512-97e0-961866178ea6",
  "spectral_ink": "019eb3b1-8c5b-7c70-bb55-9be50664d887",
  "zen-bear-v6": "019f47d5-0e06-70ac-a5cd-356188ffd21b",
  "seededit-3.0": "e2969ebb-6450-4bc4-87c9-bbdcf95840da",
  "dialogue": "019d977a-cec2-720f-9b49-b378ebdd0ab8",
  "zen-bear-v10r": "019f792b-d0a3-7b57-96a5-7972e047728e",
  "zen-bear-v9": "019f66b9-f4bd-7de6-86c9-2298d9fa3ea0",
  "luffa-v3": "019f86c9-e5d0-7919-8e88-0f9be237a4e9",
  "altair": "019ea47c-9ebe-70dc-80f8-266ed934ab7b",
  "king-crab": "019e4db0-0ab3-7133-bd41-1a837cc86114",
  "paper-lantern": "019dbb6f-f0fe-7ecd-9007-46859df360f7",
  "crepe": "019dd068-9595-7b76-8228-9c1f41ab7897",
  "mustard": "019fd4cb-9c14-7ee1-9a27-893c26096638",
  "zen-bear-v14r": "019faa36-5563-74a3-938c-1105c79bdd92",
  "blueberry-multi-inn5": "019faa8f-4c61-7783-b3bf-2dd637e58f6f",
  "lo-bah-png": "019fde11-e7c8-7394-ac43-8fd3b37ba81c",
  "luffa-x": "019ff38a-9c92-7b58-b523-dcc6b562e2c6",
  "mei-mei-lljk": "019f6814-0f42-7cc9-a0f1-b567b7af087d",
  "babylon": "019e86c6-a3dc-73ac-9adc-8c5f304dc2fb",
  "zen-bear-v16e": "019fbe65-9cbd-7cd9-8ebf-65872b864da9",
  "zen-bear-v16r": "019fbe66-bfad-7c7e-bce2-4246dbaa74ae",
  "zen-bear-v12": "019fa036-6faf-7e98-9161-cb7ade6a5b07",
  "zen-bear-v12r": "019fa034-e19d-7e83-80a2-222b80af3b9f",
  "fennelbaby": "019e0e7d-c675-76ea-864e-f73d1086e685",
  "caudipteryx": "019e527f-08f9-7b20-9d6e-0b3eeec07870",
  "kakarot-multi-6b1u": "019f44d5-e186-71f3-9fe3-6d010703e8fd",
  "zen-bear-v4": "019e9013-c17d-77f7-858a-b4d7cc454560",
  "mussaurus": "019e753c-c701-7c22-aef1-78cb6b0834da",
  "tyrannosaurus": "019e7540-fb92-7dff-bdb3-e19d21563606",
  "jalapeno": "019e760e-8204-725d-ae3b-0b5a9f820a84",
  "avalon": "019e7091-f73f-7338-b5e2-4ab5fba37dc2",
  "zen-bear-v15e": "019faee8-d644-7e74-a923-2aa38959f8f0",
  "hotate": "019ecf0b-1f4b-7bc5-9705-a609e39e3999",
  "bramble-k4dj": "019f873e-80bd-735f-ba9f-ef307128ad4f",
  "sequoia-m2vt": "019f873e-8639-71fc-b68f-ad75b335961a",
  "thistle-p8wn": "019f873e-9a35-760c-8d2a-8c6e48fb19d6",
  "qwen-image-edit": "995cf221-af30-466d-a809-8e0985f83649",
  "dandelion": "019f5eb6-03e5-76c9-92f1-e04d44f81947",
  "auto-bear-v2": "019e7565-e0cc-7f7e-ab49-a9352e70f2b4",
  "dragonfruit-multi-v2": "01a0034d-815b-7667-ba17-ec50f311a39e",
  "archaeopteryx": "019e0b3a-5f5b-745c-9416-094799115a1f",
  "snow-crab": "019e5645-ce30-73a5-82c5-6891cc7f68df",
  "grok-imagine-image-quality": "019e2e45-8f31-7ae2-ba00-214711bc2a1e",
  "porcelain": "019fac44-b246-722d-ad6c-50863aff71fb",
  "ember_drift": "019f145c-fd9c-7561-b646-3804d0878c6c",
  "red-rock": "019edc6d-f3e2-7202-85ba-127ebda8ee78",
  "horseshoe": "019fbf7c-0161-7e2c-ba1d-fa7b8eaae594",
  "dimetrodon": "019e1d88-45c1-7d54-aa6b-ccd1c8cbb409",
  "phantom_quill": "019edd50-e0d9-7fe3-9975-10cd1ecd3df0",
  "luffa-v4": "019fafa9-c4f3-76b6-a461-b125eeecf20e",
  "luffa-v5": "019fc85f-7c19-716a-8d38-4bf01e3ba6d5",
  "gemini-3.1-flash-lite-image (nano-banana-2-lite)": "019fbb94-0662-7830-808f-ee8dfe6098a2",
  "zen-bear-v15r": "019fb4d7-bd5c-784c-9297-2afc42dea1f2",
  "iron-bloom": "019ef780-25ef-7878-8b91-307f8f879d42",
  "silent-forge": "019ef782-80e5-71c3-97b9-34140ea4fe23",
  "sui-mai": "019f887c-2854-79f5-b59b-9e2f3ab5e9d9",
  "mondrian": "019dfec5-a13a-7e56-af8f-b40ab392c88e",
  "luffa-v1-myet": "019f76ab-9a6c-7fe8-a15f-3dd66761a831",
  "luffa-v2-h9o8": "019f76ab-1291-7f90-98ed-794deee91cf0",
  "zen-bear-v10": "019f715a-0a33-72de-bbbb-dcbe9199eb48",
  "qwen-image-edit-2511": "019b8194-804a-775d-86d4-c8ded9ba3e9f",
  "cosmos3-super": "019f91aa-b945-7411-a0cf-359f9f9f2360",
  "cantaloupe-multi": "019fb623-97ff-7c0e-abc4-37535b24c986",
  "qq-dan": "019fb5a5-0708-7673-af88-419c63f2d676",
  "kakarot-v2": "019e80aa-37bf-7e89-8a28-41e4ab72ed9f",
  "luffa-v8": "019fe38b-8059-77d4-929d-10f9d6663ead",
  "hunyuan-image-2.1": "a9a26426-5377-4efa-bef9-de71e29ad943",
  "mona-lisa-1": "019fe39a-b4c5-7442-850f-26c39b95b3ca",
  "wan2.6-image": "019bece2-d22d-7d91-8cc6-1d4ba4a35bbb",
  "wan2.6-t2i": "019c2473-76cc-76a0-a73d-3393599366ed",
  "baryonyx": "019e530d-2a50-75e3-95d1-a5ef41d4c24c",
  "gemini-2.5-flash-image-preview (nano-banana)": "0199ef2a-583f-7088-b704-b75fd169401d",
  "grok-imagine-image": "019cc6e2-6e4a-76c1-bf57-76b12d98dbf3",
  "wan2.5-i2i-preview": "019aeb62-c6ea-788e-88f9-19b1b48325b5",
  "cosmos3-super-agentic": "019f91af-7ebe-7b8f-87c4-f3b16070a5d0",
  "claude-sonnet-4-6-search": "019c6f55-70d6-7a9c-b89b-9a0db36a3582",
  "gpt-5.2-search": "019b1448-f74a-72de-b25d-8666618f8c5a",
  "gpt-5.1-search": "019abdb7-50a5-7c05-9308-4491d069578b",
  "gemini-3-flash-grounding": "019bda1f-3abc-783f-aac0-1ee102b247ba",
  "claude-sonnet-5-search": "019f1a07-de72-7fbe-8d82-56dbd7348360",
  "gpt-5.2-search-non-reasoning": "019bda1e-bf3f-705b-b791-36db7a6ba906",
  "grok-4-1-fast-search": "019af19c-0658-7566-9c60-112ae5bdb8db",
  "claude-sonnet-4-5-search": "019bda1f-3664-75d3-91b9-ede8f7561e44",
  "o3-search": "fbe08e9a-3805-4f9f-a085-7bc38e4b51d1",
  "gemini-2.5-pro-grounding": "b222be23-bd55-4b20-930b-a30cc84d3afd",
  "grok-4-search": "86d767b0-2574-4e47-a256-a22bcace9f56",
  "gpt-5-search": "d14d9b23-1e46-4659-b157-a3804ba7e2ef",
  "anonymous-0410": "019d888a-4f52-7a31-a253-769424b91df9",
  "openhard-2.0-search-nocot-0721": "019f8af6-f273-720b-b7d7-869c7a9d46cb",
  "openhard-1.5-search-cot-0601": "019e8a71-6abd-7d39-ac59-2070517d6854",
  "tanager-search-v4": "019f4d01-75f1-7bce-9779-0d769f32850f",
  "wild-bits": "019da20e-0d8e-718a-9187-a3fa69de67fd",
  "tanager-search": "019e0836-a13f-7e4f-ad00-3f32140afff3",
  "basalt-0303-1": "019cc4af-dae4-7d38-acf6-3c2c867138ce",
  "tanager-search-v5": "019fb8c5-4796-7f8d-bd9b-0e278b3d9de7",
  "tanager-search-v2": "019e9966-8501-77e8-85c3-c49fca914a0c",
  "basalt-0422-1-v2": "019dda58-5541-705e-9db1-fce7ac5d55e5",
  "tanager-search-v3": "019ef6b1-c0f2-7d47-a366-4085324dc49a",
  "grok-4.5-search": "019f4e39-a888-7430-a6e7-ca2c33ec78f1",
  "openhard-2.0-search-nocot-0807": "019fd7f0-b50f-75c7-a22d-1526ade8fee9",
  "gpt-5.1-search-sp": "019b2f68-97ae-75b1-9e2f-456470bd5332",
  "yotta-prime": "019ff26b-3a89-752d-8f3f-c87c660d2c00",
  "k2": "019d4231-5b3d-72d1-aa8c-04841b8eab5f",
  "sora-2-pro": "01f39601-03ed-4d66-8afb-5039c90b27ea",
  "veo-3.1-audio": "019f91b2-bf47-7455-a763-14f60c1d5f0c",
  "veo-3.1-audio-1080p": "019f91b3-a82a-7fce-b9d0-c5847008e059",
  "veo-3.1-fast-audio": "019f91b3-9bd5-72a5-ab37-1b8c8f1dfc90",
  "veo-3.1-fast-audio-1080p": "019f91b2-af51-7239-a081-9c6ca572b12b",
  "wan2.7-t2v": "019de5a8-bff1-7059-a714-a62306010c70",
  "sora-2": "043a03a9-a792-4045-9f6d-4bcd747dac43",
  "wan2.6-t2v": "019c48d2-6244-73d5-b6f0-c138efff5331",
  "wan2.5-t2v-preview": "019a74c8-5bf5-7f37-b0c4-4d597ea6f831",
  "runway-gen-4.5": "019c920d-8d0e-7625-a023-635cf4e9f5d5",
  "kling-2.5-turbo-1080p": "4cd188c8-4671-45a0-8433-dd89ce4e16a5",
  "pixel-parrot": "019c7c99-f606-714a-9791-e51f3c1ac0b5",
  "kling-o1-pro": "019c78d9-c9b1-777a-9792-e0790121359d",
  "ray-3": "fec7074d-a3a0-4f83-a487-82700fcec84d",
  "hailuo-2.3": "019a1e21-7cb0-7778-9dd0-02ed4fb3563f",
  "hailuo-02-pro": "527e3f88-c13f-404c-92b4-0dcf7eeb61e6",
  "seedance-v1-pro": "4ddc4e52-2867-49b6-a603-5aab24a566ca",
  "hailuo-02-standard": "e652c45e-8699-4392-94f0-7834e7464137",
  "kandinsky-5.0-t2v-pro": "019a997a-92dd-7588-ac3c-bdca7e81af37",
  "hunyuan-video-1.5": "019b28b8-671b-7d8c-9d32-0cd757a60a6c",
  "veo-2": "08d8dcc6-2ab5-45ae-9bf1-353480f1f7ee",
  "kling-v2.1-master": "d63b03fb-8bc8-4ed8-9a50-6ccb683ac2b1",
  "ltx-2-19b": "019bb42e-e9ee-75ca-9967-559a2bfb6c8b",
  "wan-v2.2-a14b": "264e6e2f-b66a-4e27-a859-8145ff32d6f6",
  "kandinsky-5.0-t2v-lite": "019a997a-88a7-7e5c-9214-ed2a946eb739",
  "seedance-v1-lite": "4c8dde6e-1b2c-45b9-91c3-413b2ceafffb",
  "sora": "c3d0e5c8-f4b3-417a-8cb8-2ccf757d3869",
  "ray2": "5b3383a9-6bca-4f71-8210-78895c9d84d5",
  "pika-v2.2": "86de5aea-fc0c-4c36-b65a-7afc443a32d2",
  "mochi-v1": "f4809219-14a8-47fe-9705-8685085513e7",
  "tbd": "019de0ba-9071-7116-894f-0bfef86db47c",
  "latent-sauce": "019fca99-f166-79da-a2a6-63ac6a16eb25",
  "chai-tea": "019f24c0-90db-742d-a794-22d79d2a3bf1",
  "lhotse": "019fd40c-e6c8-7d66-b5ab-72e6fa021030",
  "hailuo-3": "019fbbc9-b0ee-7912-83fe-a8afd9062c8f",
  "busy-bee": "019f961a-0589-785a-9f08-ccf9be2a3586",
  "potato": "019f9618-eac9-7ae8-9d0e-f2d8f73d3400",
  "wan-vace": "019c78d9-2a0f-7d8d-8b01-94bf9907d65e",
  "runway-gen4-aleph": "019c78da-3629-73c6-8e04-0aba8eae64c8",
  "polaris": "019ff19e-a4b0-70c0-9379-1116ca8b4457",
  "flux-3-video-20260811-i2v": "019ff26e-8f7e-70c1-8aaf-5c69fea18bf3",
  "snowflake": "019c05a7-15e7-7305-adc2-0d5939fd6799",
  "grok-imagine-video-1.5-preview-720p": "019e8ae6-4cee-76dc-9c2d-d3a646f5a5c9",
  "bubble-tea": "019ee7e7-87ad-78d6-aaf2-486832e822f5",
  "runway-gen4-turbo": "0754baa1-ab91-42d0-ba74-522aa8e5b8e2",
  "happyhorse-1.1": "019f05cc-d477-712a-a9c8-3a3ec1c61324",
  "cold_brew": "019f24bf-9c2c-74dc-b218-deddd57fa496",
  "lighthouse": "01a003a5-fdf1-7294-831f-08fcd8711db0",
  "culumus": "019ee155-911f-7ca5-a87e-909dbd0dcfd7",
  "matcha_latte": "019f1009-0843-7d0e-8f25-15085fa931aa",
  "kling-v3": "019c59fa-6567-7c42-97af-f51b52ce47d5",
  "alpaca1.0": "019fab37-630f-73b3-a79c-b846021f7bfb",
  "hailuo-2.3-fast": "019a36dd-5d6c-7f15-8598-4755f4c34e28",
  "sprout": "019f9cf8-e13c-7f9b-b0c2-804374374a24",
  "rigel": "019fb0ad-d13a-73b4-b4bb-44df67c8a889",
  "veo-3.1-fast-audio-4k": "019f91b2-b157-77bf-bbb8-59763e6625db",
  "hailuo-02-fast": "58060613-41dc-478b-97a0-6d9c4f0c722a",
  "kling-v2.1-standard": "ea96cfc8-953a-4c3c-a229-1107c55b7479",
  "grok-imagine-video": "019c78d9-8148-794d-ba5e-59c1a29a1dc3",
  "kling-o3-pro": "019c78d9-ffe4-7a3a-913f-9570e3927788",
  "wan2.6-i2v": "019c48d2-0f86-701d-beb2-af070edd1147",
  "wan2.7-i2v": "019e1cd6-1907-7b7c-837c-33a5a3b33b95",
  "gemini-omni-flash": "019fbb93-f92a-751c-b418-155052fcc6f8",
  "flux-3-video": "019fde42-61fa-7d12-9f3f-6d2fc64365f7",
  "kandinsky-5.0-i2v-pro": "019c8d5a-ebf3-78a9-b086-33719c7be210",
  "veo-3.1-audio-4k": "019f91b3-6ea2-744a-b698-d09fbadea9fa"
}



class TokenStore:
    """In-memory store for cookies, reCAPTCHA tokens, and model list.

    Populated by the browser extension via ``POST /push``.
    Consumed by the ArenaClient when making upstream requests.
    """

    def __init__(self) -> None:
        self.cookies: dict[str, str] = {}
        self.auth_token: str = ""
        self.cf_clearance: str = ""
        self.v3_tokens: list[dict[str, Any]] = []  # [{token, action, ts}]
        self.v2_token: dict[str, Any] | None = None
        self.last_push: float = 0.0
        self.last_token_push: float = 0.0
        self.models: list[dict[str, Any]] = []
        self.text_models: dict[str, str] = {}  # publicName -> id
        self.image_models: dict[str, str] = {}
        self.vision_models: list[str] = []
        self.next_actions: dict[str, str] = {}
        self.current_evaluation_id: str | None = None
        self.current_evaluation_model: str | None = None
        self.pushed_user_id: str | None = None

    @property
    def active(self) -> bool:
        """True if the extension has pushed data recently (within 120s)."""
        return self.last_push > 0 and (time.time() - self.last_push < 120)

    def push(self, data: dict[str, Any]) -> None:
        """Accept a push payload from the browser extension."""
        self.last_push = time.time()

        if data.get("cookies"):
            self.cookies = data["cookies"]
        # Account id for verification (which arena account is pushing)
        if self.cookies.get("arena-user-id"):
            self.pushed_user_id = self.cookies["arena-user-id"]
        # Try auth_token from payload first, then from cookies dict
        if data.get("auth_token"):
            self.auth_token = data["auth_token"]
        elif self.cookies:
            self.auth_token = (
                self.cookies.get("arena-auth-prod-v1.0")
                or self.cookies.get("arena-auth-prod-v1")
                or self.cookies.get("__Secure-next-auth.session-token")
                or self.cookies.get("next-auth.session-token")
                or ""
            )
        if data.get("cf_clearance") or self.cookies.get("cf_clearance"):
            self.cf_clearance = data.get("cf_clearance") or self.cookies.get("cf_clearance", "")

        # V3 tokens
        dropped_short = 0
        dropped_stale = 0
        for t in data.get("v3_tokens", []):
            tok = t.get("token", "")
            if not tok or len(tok) < 20:
                dropped_short += 1
                continue
            age = t.get("age_ms", 0)
            if age > 120_000:
                dropped_stale += 1
                continue
            if any(x["token"] == tok for x in self.v3_tokens):
                continue
            self.v3_tokens.append({
                "token": tok,
                "action": t.get("action", "chat_submit"),
                "ts": time.time() - age / 1000,
            })
        while len(self.v3_tokens) > 20:
            self.v3_tokens.pop(0)

        # V2 token
        v2 = data.get("v2_token")
        if v2 and isinstance(v2, dict):
            tok = v2.get("token", "")
            if tok and v2.get("age_ms", 0) < 120_000:
                self.v2_token = {
                    "token": tok,
                    "ts": time.time() - v2.get("age_ms", 0) / 1000,
                }

        if data.get("v3_tokens") or v2:
            self.last_token_push = time.time()

        # Pin to the eval the user currently has open in the arena tab, so the
        # bridge can post into it instead of creating fresh evals (creation is
        # what arena rate-limits).
        if data.get("current_evaluation_id"):
            self.current_evaluation_id = data["current_evaluation_id"]

        # Models
        if data.get("models"):
            self._update_models(data["models"])

        # Next actions
        if data.get("next_actions"):
            self.next_actions.update(data["next_actions"])

        logger.info(
            "token_store_push",
            cookies_count=len(self.cookies),
            v3_tokens=len(self.v3_tokens),
            dropped_short=dropped_short,
            dropped_stale=dropped_stale,
            has_v2=bool(self.v2_token),
            text_models=len(self.text_models),
            mint=data.get("debug_mint"),
        )

    def _update_models(self, models: list[dict[str, Any]]) -> None:
        self.models = models
        self.text_models = {}
        self.image_models = {}
        self.vision_models = []
        for m in models:
            name = m.get("publicName", "") or m.get("public_name", "")
            mid = m.get("id", "")
            caps = m.get("capabilities", {})
            out_caps = caps.get("outputCapabilities", caps.get("output_capabilities", []))
            in_caps = caps.get("inputCapabilities", caps.get("input_capabilities", []))
            if not out_caps:
                out_caps = ["text"]
            if "text" in out_caps:
                self.text_models[name] = mid
            if "image" in out_caps:
                self.image_models[name] = mid
            if "image" in in_caps:
                self.vision_models.append(name)

    def _prune_v3(self, max_age: float | None = None) -> None:
        """Drop v3 tokens older than their 120s TTL (or a stricter max_age)."""
        now = time.time()
        ttl = max_age if max_age is not None else 120.0
        self.v3_tokens = [t for t in self.v3_tokens if now - t["ts"] < ttl]

    def has_v3_token(self, max_age: float | None = None) -> bool:
        """Non-destructive check for an available v3 token."""
        ttl = max_age if max_age is not None else 120.0
        now = time.time()
        return any(now - t["ts"] < ttl for t in self.v3_tokens)

    def has_v2_token(self, max_age: float | None = None) -> bool:
        """Non-destructive check for an available, unexpired v2 token."""
        ttl = max_age if max_age is not None else 120.0
        return bool(self.v2_token and (time.time() - self.v2_token["ts"] < ttl))

    def pop_v3_token(self, max_age: float | None = None) -> str | None:
        """Pop the oldest valid v3 reCAPTCHA token."""
        self._prune_v3(max_age)
        if not self.v3_tokens:
            return None
        token: str = self.v3_tokens.pop(0)["token"]
        return token

    def pop_v2_token(self, max_age: float | None = None) -> str | None:
        """Pop the v2 reCAPTCHA token (single-use)."""
        ttl = max_age if max_age is not None else 120.0
        if not self.v2_token:
            return None
        if time.time() - self.v2_token["ts"] > ttl:
            self.v2_token = None
            return None
        token: str = self.v2_token["token"]
        self.v2_token = None
        return token

    def resolve_model_id(self, model_name: str) -> str:
        """Resolve a public model name to an internal Arena UUID.

        Priority:
          1. Models pushed by the extension (text_models, image_models)
          2. Hardcoded MODEL_ID_MAP fallback
          3. Return as-is (assume it's already an internal UUID)
        """
        if model_name in self.text_models:
            return self.text_models[model_name]
        if model_name in self.image_models:
            return self.image_models[model_name]
        if model_name in MODEL_ID_MAP:
            mid = MODEL_ID_MAP[model_name]
            logger.debug("model_id_from_hardcoded_map", model=model_name, id=mid)
            return mid
        all_ids = (
            set(self.text_models.values())
            | set(self.image_models.values())
            | set(MODEL_ID_MAP.values())
        )
        if model_name in all_ids:
            return model_name
        logger.warning("model_id_not_found", model=model_name)
        return model_name

    def set_evaluation(self, eval_id: str, model_id: str) -> None:
        """Store the current evaluation ID for conversation reuse."""
        self.current_evaluation_id = eval_id
        self.current_evaluation_model = model_id
        logger.info("evaluation_stored", eval_id=eval_id, model_id=model_id)

    def get_evaluation(self, model_id: str) -> str | None:
        """Return the stored evaluation ID if it matches the given model, or None."""
        if self.current_evaluation_model == model_id and self.current_evaluation_id:
            return self.current_evaluation_id
        return None

    def get_pinned_evaluation(self) -> str | None:
        """Return the eval id the browser tab currently has open (no model check)."""
        if self.current_evaluation_id and self.active:
            return self.current_evaluation_id
        return None

    def build_cookie_header(self) -> str:
        """Build a Cookie header string from stored cookies."""
        parts = []
        for k, v in self.cookies.items():
            parts.append(f"{k}={v}")
        return "; ".join(parts)

    def get_model_names(self) -> list[str]:
        """Return the list of available text model public names."""
        return list(self.text_models.keys())

    def status(self) -> dict[str, Any]:
        """Return a summary for the /status endpoint."""
        now = time.time()
        valid_v3 = [t for t in self.v3_tokens if now - t["ts"] < 120]
        rev = {mid: name for name, mid in self.text_models.items()}
        return {
            "active": self.active,
            "last_push_ago": round(now - self.last_push, 1) if self.last_push else None,
            "v3_tokens": len(valid_v3),
            "has_v2": bool(self.v2_token and now - self.v2_token["ts"] < 120),
            "has_auth": bool(self.auth_token),
            "has_cf": bool(self.cf_clearance),
            "text_models": len(self.text_models),
            "image_models": len(self.image_models),
            "next_actions": list(self.next_actions.keys()),
            "current_eval_id": self.current_evaluation_id,
            "current_eval_model": self.current_evaluation_model,
            "pushed_user_id": self.pushed_user_id,
            "cookie_keys": sorted(self.cookies.keys()),
            "deepseek_id": self.text_models.get("deepseek-v4-flash-max-20260731"),
            "id_019ebf6a": rev.get("019ebf6a-94d4-7649-b704-1dbbd5eb0942"),
            "id_019fb95f": rev.get("019fb95f-214d-79ba-bf8c-2b1749f1feca"),
        }


# Global singleton
token_store = TokenStore()
