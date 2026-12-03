"""services/openai_images 테스트. 클라이언트는 가짜로 주입한다."""

import base64
import io
import unittest
from types import SimpleNamespace

import httpx
import openai
from PIL import Image

from services import openai_images


def png_b64(color) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (3, 5), color).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


class FakeImages:
    def __init__(self, response):
        self.response = response
        self.calls: list[dict] = []

    def edit(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def fake_client(response):
    return SimpleNamespace(images=FakeImages(response))


class EditTest(unittest.TestCase):
    def test_one_edit_call_with_the_agreed_settings_and_images_in_order(self):
        client = fake_client(SimpleNamespace(data=[SimpleNamespace(b64_json=png_b64("red"))], usage=None))
        inputs = [Image.new("RGB", (2, 2), "blue"), Image.new("RGB", (4, 4), "green")]
        openai_images.edit(inputs, "PROMPT", client=client)

        (call,) = client.images.calls
        self.assertEqual(call["model"], "gpt-image-2.6-sunburst")
        self.assertEqual(call["size"], "1696x2544")
        self.assertEqual(call["quality"], "high")
        self.assertEqual(call["complexity"], "high")
        self.assertEqual(call["prompt"], "PROMPT")
        sent = [Image.open(io.BytesIO(f[1])) for f in call["image"]]
        self.assertEqual([im.size for im in sent], [(2, 2), (4, 4)])
        self.assertEqual(sent[0].convert("RGB").getpixel((0, 0)), (0, 0, 255))

    def test_returns_the_decoded_image_and_token_usage(self):
        usage = SimpleNamespace(input_tokens=10, output_tokens=20, total_tokens=30)
        client = fake_client(SimpleNamespace(data=[SimpleNamespace(b64_json=png_b64("red"))], usage=usage))
        result = openai_images.edit([Image.new("RGB", (2, 2))], "P", client=client)
        self.assertEqual(len(result.images), 1)
        self.assertEqual(result.images[0].size, (3, 5))
        self.assertEqual(result.usage, {"prompt_tokens": 10, "output_tokens": 20, "total_tokens": 30})

    def test_response_without_image_returns_no_images_instead_of_raising(self):
        """빈 응답 재요청 여부는 호출자가 정한다."""
        for data in ([], None, [SimpleNamespace(b64_json=None)]):
            client = fake_client(SimpleNamespace(data=data, usage=None))
            result = openai_images.edit([Image.new("RGB", (2, 2))], "P", client=client)
            self.assertEqual(result.images, [])


    def _bad_request(self, code):
        request = httpx.Request("POST", "https://api.openai.com/v1/images/edits")
        response = httpx.Response(400, request=request)
        return openai.BadRequestError("rejected", response=response,
                                      body={"code": code, "message": "rejected"})

    def test_a_moderation_block_is_an_empty_result_so_the_caller_can_retry_once(self):
        images = SimpleNamespace(edit=lambda **kw: (_ for _ in ()).throw(self._bad_request("moderation_blocked")))
        result = openai_images.edit([Image.new("RGB", (2, 2))], "P", client=SimpleNamespace(images=images))
        self.assertEqual(result.images, [])

    def test_other_bad_requests_still_raise(self):
        images = SimpleNamespace(edit=lambda **kw: (_ for _ in ()).throw(self._bad_request("invalid_size")))
        with self.assertRaises(openai.BadRequestError):
            openai_images.edit([Image.new("RGB", (2, 2))], "P", client=SimpleNamespace(images=images))

    def test_uploads_carry_no_exif_or_other_metadata(self):
        client = fake_client(SimpleNamespace(data=[], usage=None))
        image = Image.new("RGB", (2, 2), "blue")
        exif = Image.Exif()
        exif[0x010F] = "CameraMaker"
        image.info["exif"] = exif.tobytes()
        image.info["icc_profile"] = b"fake-icc-profile"
        openai_images.edit([image], "P", client=client)
        data = client.images.calls[0]["image"][0][1]
        for marker in (b"eXIf", b"Exif", b"CameraMaker", b"iCCP"):
            self.assertNotIn(marker, data)

if __name__ == "__main__":
    unittest.main()
