"""Products and courses."""

from app.models.product import Product


async def test_health_and_ready(client):
    assert (await client.get("/health")).json()["status"] == "healthy"
    assert (await client.get("/ready")).json() == {"status": "ready"}


async def test_responses_carry_security_and_correlation_headers(client):
    response = await client.get("/health", headers={"X-Request-ID": "req-123"})
    assert response.headers["X-Request-ID"] == "req-123"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "X-Response-Time" in response.headers
    generated = await client.get("/health")
    assert len(generated.headers["X-Request-ID"]) == 36


async def test_list_products_filters_and_paginates(client, db, product):
    db.add_all(
        [
            Product(title="Hidden Kit", slug="hidden", is_active=False, collection="kits"),
            Product(title="FinOps Guide", slug="finops-guide", collection="guides"),
        ]
    )
    await db.commit()

    everything = (await client.get("/products")).json()
    assert everything["total"] == 2
    assert {p["slug"] for p in everything["products"]} == {"landing-zone-kit", "finops-guide"}

    kits = (await client.get("/products", params={"collection": "kits"})).json()
    assert [p["slug"] for p in kits["products"]] == ["landing-zone-kit"]

    searched = (await client.get("/products", params={"search": "finops"})).json()
    assert [p["slug"] for p in searched["products"]] == ["finops-guide"]

    paged = (await client.get("/products", params={"limit": 1, "page": 2})).json()
    assert len(paged["products"]) == 1 and paged["total"] == 2

    assert (await client.get("/products", params={"limit": 0})).status_code == 422


async def test_get_product_by_slug(client, product):
    found = await client.get("/products/landing-zone-kit")
    assert found.status_code == 200
    assert found.json()["title"] == "Landing Zone Kit"
    assert (await client.get("/products/missing")).status_code == 404
    assert repr(product) == "<Product Landing Zone Kit>"


async def test_get_products_by_collection(client, product):
    body = (await client.get("/products/collection/kits")).json()
    assert body["total"] == 1
    assert (await client.get("/products/collection/none")).json()["total"] == 0


async def test_courses_listing_and_detail(client, course):
    listed = (await client.get("/courses")).json()
    assert [c["slug"] for c in listed] == ["cloud-basics"]
    assert (await client.get("/courses/cloud-basics")).json()["title"] == "Cloud Basics"
    assert (await client.get("/courses/missing")).status_code == 404


async def test_enrollment_and_progress(client, course, auth_headers):
    headers, _ = auth_headers
    update = {"module_id": "m1", "completed": True}

    not_enrolled = await client.put("/courses/cloud-basics/progress", json=update, headers=headers)
    assert not_enrolled.status_code == 404

    enrolled = await client.post("/courses/cloud-basics/enroll", headers=headers)
    assert enrolled.status_code == 200
    again = await client.post("/courses/cloud-basics/enroll", headers=headers)
    assert again.status_code == 400

    progressed = await client.put("/courses/cloud-basics/progress", json=update, headers=headers)
    assert progressed.json() == {"progress": {"m1": True}}

    # A course with enrollments must still serialise, and must not reveal them.
    listed = await client.get("/courses")
    assert listed.status_code == 200
    assert "enrollments" not in listed.json()[0]
    assert "enrollments" not in (await client.get("/courses/cloud-basics")).json()

    assert (await client.post("/courses/missing/enroll", headers=headers)).status_code == 404
    missing = await client.put("/courses/missing/progress", json=update, headers=headers)
    assert missing.status_code == 404
