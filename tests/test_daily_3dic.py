"""Offline, public/synthetic metadata; no credentials, model calls, GitHub posts or packages."""
from contextlib import redirect_stdout
from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import daily_3dic as d

DAY = date(2026, 12, 22)

def record(num=1, **changes):
    p = dict(title=f"Hybrid bonding for 3D integrated circuits {num}", source="arXiv",
             arxiv=f"2612.{num:05}", doi="", venue="arXiv（预印本）", published=DAY.isoformat(),
             abstract=f"We evaluate face-to-face hybrid bonding in silicon chiplets using a simulated workload {num}.")
    return {**p, **changes}

def result(i=0, **changes):
    return {"id":i, "category":"eda", "problem":"端子选择受限。",
            "contribution":"联合优化布线与端子。","validation":"作者用仿真验证。",
            "limit":"未验证制造。","evidence":"hybrid bonding", **changes}

def bundle(ps, failed=()):
    return {"date":DAY.isoformat(),"items":d.shortlist(ps, set(), DAY),"unavailable":list(failed)}

class TestDaily(unittest.TestCase):
    def test_relevance_and_freshness(self):
        reject = ["3D Gaussian splatting for heart reconstruction", "Planar 2.5D chiplet floorplanning",
                  "Better software search on HBM GPUs"]
        p = [record(i, title=t, abstract=t + ". " + "We evaluated the algorithm in a silicon computing system. "*2)
             for i,t in enumerate(reject,2)]
        p += [record(15, published=(DAY-timedelta(days=7)).isoformat()),record(16, published="2027-01-01"),
              record(17, abstract="No abstract"),record(18, published="unknown")]
        self.assertEqual([q["arxiv"] for q in d.shortlist([record(),*p],set(),DAY)],["2612.00001"])

    def test_dedupe_across_sources_title_id_and_edition(self):
        a=record()
        b=record(2, title=a["title"].upper().replace(" ","-"), arxiv="", doi="10.1234/foo", source="Crossref")
        c=record(3, title="Alternate hybrid bonding title", arxiv="", doi=b["doi"])
        group = d.shortlist([a,b,c],set(),DAY)
        self.assertEqual(len(group),1)
        self.assertEqual((group[0]["arxiv"],group[0]["doi"]),(a["arxiv"],b["doi"]))
        self.assertEqual(d.shortlist([a,b,c],d.identities(c),DAY),[])
        self.assertEqual(d.shortlist([a,b,c],d.identities(a),DAY),[])

    def test_arxiv_and_crossref_protocol(self):
        xml=b"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
        <entry><id>http://arxiv.org/abs/2612.00001v2</id><title>3D IC Test</title>
        <summary>Test paper.</summary><published>2026-12-22T15:00:00Z</published>
        <arxiv:doi>10.1234/test</arxiv:doi></entry></feed>"""
        with patch.object(d,"read_url",return_value=xml) as net:
            p=list(d.arxiv_papers(DAY,DAY))
            self.assertEqual((p[0]["arxiv"],p[0]["doi"]),("2612.00001","10.1234/test"))
            self.assertIn("submittedDate",net.call_args.args[0])
        cross={"message":{"items":[{"DOI":"10.1234/A","type":"journal-article","title":["stacked chips"],
              "abstract":"<jats:p>Test.</jats:p>","published":{"date-parts":[[2026,12,22]]}}]}}
        with patch.object(d,"read_url",return_value=json.dumps(cross)):
            p=list(d.crossref_papers(DAY,DAY))
        self.assertEqual((p[0]["doi"],p[0]["published"],p[0]["abstract"]),("10.1234/a",DAY.isoformat(),"Test."))

    def test_arxiv_api_error_not_empty(self):
        with patch.object(d,"read_url",return_value=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/api/errors#retry</id></entry></feed>'):
            with self.assertRaises(ValueError):
                list(d.arxiv_papers(DAY,DAY))

    def test_source_outages_distinguished(self):
        bad=Mock(side_effect=RuntimeError("rate limited"))
        with self.assertRaisesRegex(RuntimeError,"All discovery"):
            d.fetch_sources(DAY,{"arXiv":bad})
        self.assertEqual(d.fetch_sources(DAY,{"arXiv":bad,"Crossref":lambda *_:[]}),([],["arXiv"]))
        with self.assertRaisesRegex(RuntimeError,"incomplete"):
            d.check_empty([],["arXiv"])
        with self.assertRaisesRegex(RuntimeError,"incomplete"):
            d.review(bundle([record()],["arXiv"]),lambda _:{"selected":[]})

    def test_get_retry_and_post_not_retried(self):
        url="https://export.arxiv.org/api/query"
        response=Mock()
        response.__enter__=Mock(return_value=response)
        response.__exit__=Mock(return_value=False)
        response.read.return_value=b"ok"
        retry=d.error.HTTPError(url,503,"unavailable",{"Retry-After":"4"},None)
        with patch.object(d.request,"urlopen",side_effect=[retry,TimeoutError(),response]) as net, \
                patch.object(d.time,"sleep") as delay:
            self.assertEqual(d.read_url(url),b"ok")
            self.assertEqual(net.call_count,3)
            self.assertEqual([x.args[0] for x in delay.call_args_list],[4,12])
        with patch.object(d.request,"urlopen",side_effect=retry) as net, patch.object(d.time,"sleep") as delay:
            with self.assertRaisesRegex(RuntimeError,"HTTP 503"):
                d.read_url(url,payload={"x":1})
            net.assert_called_once()
            delay.assert_not_called()
        longwait=d.error.HTTPError(url,429,"limited",{"Retry-After":"120"},None)
        with patch.object(d.request,"urlopen",side_effect=longwait) as net, patch.object(d.time,"sleep") as delay:
            with self.assertRaisesRegex(RuntimeError,"HTTP 429"):
                d.read_url(url)
            net.assert_called_once()
            delay.assert_not_called()

    def test_datacite_fallback_uses_submitted_date_and_dedupes(self):
        def entry(i, submitted, doi=None):
            p=record(i)
            return {"id":doi or ("10.48550/arxiv."+p["arxiv"]), "attributes":{
                "titles":[{"title":p["title"]}], "descriptions":[{"descriptionType":"Abstract","description":p["abstract"]}],
                "dates":[{"date":DAY.isoformat(),"dateType":"Updated"},
                         {"date":submitted,"dateType":"Submitted","dateInformation":"v1"}]}}
        rows=[entry(1,DAY.isoformat()+"T01:00:00Z"),entry(2,(DAY-timedelta(days=8)).isoformat()),
              entry(3,DAY.isoformat(),"10.1234/unrelated"),entry(4,"unknown")]
        with patch.object(d,"read_url",return_value=json.dumps({"data":rows})) as net:
            p=list(d.datacite_arxiv_papers(DAY-timedelta(days=6),DAY))
        self.assertEqual([(x["arxiv"],x["published"]) for x in p],[("2612.00001",DAY.isoformat())])
        self.assertEqual(d.shortlist(p,d.identities(record()),DAY),[])
        self.assertEqual(len(d.shortlist([record(),*p],set(),DAY)),1)
        self.assertIn("api.datacite.org/dois?",net.call_args.args[0])

    def test_fallback_is_partial_not_verified_empty(self):
        with patch.object(d,"arxiv_papers",side_effect=RuntimeError("export.arxiv.org: HTTP 503")), \
             patch.object(d,"crossref_papers",return_value=[]), \
             patch.object(d,"datacite_arxiv_papers",return_value=[record()]) as alternate:
            data,failed=d.fetch_sources(DAY)
            self.assertEqual(failed,["arXiv"])
            self.assertEqual(len(data),1)
            alternate.assert_called_once()
            selected=d.review(bundle(data,failed),lambda _ : {"selected":[result()]})
            self.assertIn("检索不完整",d.render(selected))
        with patch.object(d,"arxiv_papers",side_effect=RuntimeError("x")), \
             patch.object(d,"crossref_papers",side_effect=RuntimeError("x")), \
             patch.object(d,"datacite_arxiv_papers",side_effect=RuntimeError("x")):
            with self.assertRaisesRegex(RuntimeError,"All discovery"):
                d.fetch_sources(DAY)

    def test_partial_no_candidates_deferred_no_model_no_post(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); output=p/"out.json"; env=p/"outputs"; summary=p/"summary"
            with patch.dict(os.environ,{"GITHUB_OUTPUT":str(env),"GITHUB_STEP_SUMMARY":str(summary)}), \
                 patch.object(d,"collect",side_effect=d.IncompleteDiscovery(["arXiv"])), \
                 patch.object(d,"vertex") as model,patch.object(d,"read_url") as net:
                with patch.object(sys,"argv",["daily_3dic","discover","--out",str(output)]), redirect_stdout(io.StringIO()) as result_out:
                    d.main()
                got=json.loads(output.read_text())
                self.assertEqual(got["status"],"deferred")
                self.assertEqual(got["unavailable"],["arXiv"])
                self.assertEqual(got["items"],[])
                self.assertIn("status=deferred",env.read_text())
                self.assertIn("not a verified empty day",result_out.getvalue())
                self.assertIn("deferred",summary.read_text())
                d.publish(got)
                model.assert_not_called()
                net.assert_not_called()

    def test_zero_calls_for_empty(self):
        model=Mock()
        self.assertEqual(d.review(bundle([]),model)["items"],[])
        model.assert_not_called()
        with patch.object(d,"read_url") as net:
            d.publish(bundle([]))
            net.assert_not_called()

    def test_review_validation(self):
        b=bundle([record()])
        self.assertEqual(d.review(b,lambda _:{"selected":[]})["items"],[])
        bads = [[result(4)], [result(True)], [result(),result()], [result(category="whatever")],
                [result(evidence="We really taped this out")], [result(problem="")], [result()]*5]
        for bad in bads:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                d.review(b,lambda _:{"selected":bad})

    def test_four_sections_boundaries_links_no_invented_metadata(self):
        b=bundle([record(n) for n in range(1,5)])
        res=d.review(b,lambda _:{"selected":[result(i,category=k, title="fabricated") for i,k in enumerate(d.CATEGORIES)]})
        text=d.render(res)
        self.assertEqual(text.count("\n## "),4)
        self.assertEqual(text.count("**证据边界：**"),4)
        self.assertEqual(text.count("](https://arxiv.org/abs/"),4)
        self.assertNotIn("fabricated",text)
        self.assertEqual(d.render(d.review(b,lambda _:{"selected":[result()]})).count("本期无入选"),3)

    def test_downstream_inert_data(self):
        text=d.md("<img> @someone [evil](https://example.com/) <!-- comment -->")
        self.assertNotIn("<",text)
        self.assertNotIn("@",text)
        self.assertNotIn("https://",text)

    def test_reported_ids_across_closed_issues_and_versions(self):
        pub=d.review(bundle([record()]),lambda _:{"selected":[result()]})
        issue={"title":d.daily_title(DAY),"body":d.render(pub),"user":{"login":"github-actions[bot]"},"state":"closed"}
        old={"title":"📚 Paper Review - 2026-12-20","body":"http://arxiv.org/abs/2612.12345v2","user":issue["user"]}
        k,t=d.history([issue,old])
        self.assertEqual(t,{d.daily_title(DAY)})
        self.assertTrue(set(pub["items"][0]["keys"])<=k)
        self.assertIn(d.hkey("arxiv:2612.12345"),k)
        self.assertEqual(d.history([{**issue,"user":{"login":"other"}}]),(set(),set()))
        with patch.object(d,"load_history",return_value=(k,t)), patch.object(d,"read_url") as net:
            d.publish(pub)
            net.assert_not_called()

    def test_model_provider_and_budget(self):
        body={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":'{"selected":[]}'}]}}]}
        with patch.dict(os.environ, {"VERTEX_PROJECT_ID":"example-project","VERTEX_TOKEN":"dummy-local-test","VERTEX_MODEL":""}), \
             patch.object(d,"read_url",return_value=json.dumps(body)) as net:
            self.assertEqual(d.vertex([]),{"selected":[]})
            url,headers,request=net.call_args.args
            self.assertTrue(url.endswith("/global/publishers/google/models/gemini-4-hydrogen:generateContent"))
            self.assertEqual(request["generationConfig"]["maxOutputTokens"],4800)
        with patch.dict(os.environ,{},clear=True), self.assertRaises(ValueError):
            d.vertex([])

    def test_cli_discover_to_publish_same_edition_only_once(self):
        today=d.datetime.now(d.timezone(d.timedelta(hours=8))).date().isoformat()
        issues=[]
        def fake_net(url, headers=None,payload=None,**_):
            if payload is None and "/issues?" in url:
                return json.dumps(issues).encode()
            if url.endswith("/issues") and payload:
                issues.append({**payload,"user":{"login":"github-actions[bot]"}})
                return b'{"number": 1}'
            raise AssertionError("unexpected network request")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"GITHUB_REPOSITORY":"o/r","GH_TOKEN":"test","GITHUB_OUTPUT":""}), \
             patch.object(d,"fetch_sources",return_value=([record(published=today)],[])), \
             patch.object(d,"vertex",return_value={"selected":[result()]}), patch.object(d,"read_url",side_effect=fake_net):
            base=Path(tmp); candidates=base/"c.json"; digest=base/"d.json"
            for args in [["discover","--out",str(candidates)],["review","--input",str(candidates),"--out",str(digest)],
                         ["render","--input",str(digest)],["publish","--input",str(digest)],["publish","--input",str(digest)]]:
                with patch.object(sys,"argv",["daily_3dic",*args]), redirect_stdout(io.StringIO()):
                    d.main()
            self.assertEqual(len(issues),1)
            self.assertIn("证据边界",issues[0]["body"])

if __name__ == "__main__":
    unittest.main()

