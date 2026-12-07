document.addEventListener("DOMContentLoaded", () => {
    const filterForm = document.getElementById("filter-form");
    const resetFiltersBtn = document.getElementById("reset-filters-btn");
    const listingsContainer = document.getElementById("listings-container");

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text ?? "";
        return div.innerHTML;
    }

    function renderListings(listings) {
        if (!listingsContainer) return;

        if (!listings || listings.length === 0) {
            listingsContainer.innerHTML =
                '<p class="empty-state">Brak ogłoszeń spełniających wybrane kryteria.</p>';
            return;
        }

        listingsContainer.innerHTML = listings
            .map((item) => {
                const detailUrl = `/listings/${item.id}`;
                const priceText = item.price ? escapeHtml(item.price) : "Do uzgodnienia";
                const thumbSrc = item.thumbnail ? escapeHtml(item.thumbnail) : "/static/default-listing.svg";
                const thumbHtml = `<a href="${detailUrl}" class="listing-thumb-link"><img src="${thumbSrc}" alt="${escapeHtml(item.title)}" class="listing-thumb"></a>`;
                const editBtn = item.can_edit
                    ? `<a href="/listings/${item.id}/edit" class="btn btn-secondary">Edytuj</a>`
                    : "";
                const toggleBtn = item.can_toggle_status
                    ? `<button type="button" class="btn btn-warning toggle-status-btn" data-id="${item.id}">Zmień status</button>`
                    : "";
                const deleteBtn = item.can_delete
                    ? `<button type="button" class="btn btn-danger delete-listing-btn" data-id="${item.id}">Usuń</button>`
                    : "";

                const actionsHtml =
                    editBtn || toggleBtn || deleteBtn
                        ? `<div class="listing-actions">${editBtn}${toggleBtn}${deleteBtn}</div>`
                        : "";

                return `
                    <article class="listing-card listing-card-clickable" data-id="${item.id}" data-url="${detailUrl}">
                        <div class="listing-card-layout">
                            ${thumbHtml}
                            <div class="listing-card-body">
                                <div class="listing-header">
                                    <h3><a href="${detailUrl}" class="listing-title-link">${escapeHtml(item.title)}</a></h3>
                                </div>
                                <p class="listing-meta">
                                    <span>Kategoria: <strong>${escapeHtml(item.category_name)}</strong></span>
                                    <span>Autor: <strong><a href="/users/${item.author_id}" class="author-link">${escapeHtml(item.author_name)}</a></strong></span>
                                    <span>Cena: <strong>${priceText}</strong></span>
                                    ${item.address ? `<span>Lokalizacja: <strong>${escapeHtml(item.address)}</strong>${item.distance_km !== null && item.distance_km !== undefined && item.distance_km > 0 ? ` (${item.distance_km} km)` : ""}</span>` : ""}
                                </p>
                                <p class="listing-description listing-description-preview">${escapeHtml(item.description)}</p>
                                <p class="listing-date">Dodano: ${escapeHtml(item.created_at)}</p>
                                ${actionsHtml}
                            </div>
                        </div>
                    </article>
                `;
            })
            .join("");
    }

    async function fetchFilteredListings() {
        if (!filterForm) return;
        const categoryId = document.getElementById("filter-category").value;
        const query = document.getElementById("filter-query").value.trim();
        const locationEl = document.getElementById("filter-location");
        const radiusEl = document.getElementById("filter-radius");
        const location = locationEl ? locationEl.value : "";
        const radius = radiusEl ? radiusEl.value : "0";

        const params = new URLSearchParams();
        if (categoryId) params.set("category_id", categoryId);
        if (query) params.set("q", query);
        if (location) {
            params.set("location", location);
            if (radius && radius !== "0") {
                params.set("radius", radius);
            }
        }

        try {
            const response = await fetch(`/api/listings?${params.toString()}`);
            if (!response.ok) {
                throw new Error("Błąd pobierania ogłoszeń.");
            }
            const data = await response.json();
            renderListings(data.listings);
        } catch (err) {
            console.error(err);
            alert("Nie udało się pobrać ogłoszeń.");
        }
    }

    if (filterForm) {
        filterForm.addEventListener("submit", (event) => {
            event.preventDefault();
            fetchFilteredListings();
        });
    }

    if (resetFiltersBtn && filterForm) {
        resetFiltersBtn.addEventListener("click", () => {
            document.getElementById("filter-category").value = "";
            document.getElementById("filter-query").value = "";
            const locationEl = document.getElementById("filter-location");
            const radiusEl = document.getElementById("filter-radius");
            if (locationEl) locationEl.value = "";
            if (radiusEl) radiusEl.value = "0";
            fetchFilteredListings();
        });
    }

    document.addEventListener("click", async (event) => {
        const thumbBtn = event.target.closest(".detail-thumb-btn");
        if (thumbBtn) {
            const mainImg = document.getElementById("detail-main-image");
            if (mainImg && thumbBtn.dataset.src) {
                mainImg.src = thumbBtn.dataset.src;
                document.querySelectorAll(".detail-thumb-btn").forEach((btn) => {
                    btn.classList.remove("active");
                });
                thumbBtn.classList.add("active");
            }
            return;
        }

        const toggleBtn = event.target.closest(".toggle-status-btn");
        if (toggleBtn) {
            const listingId = toggleBtn.dataset.id;
            try {
                const response = await fetch(`/api/listings/${listingId}/status`, {
                    method: "PATCH",
                });
                const data = await response.json();
                if (!response.ok) {
                    alert(data.error || "Brak uprawnień do zmiany statusu.");
                    return;
                }
                const card = toggleBtn.closest(".listing-card, .listing-detail-card");
                const badge = card ? card.querySelector(".status-badge") : null;
                if (badge) {
                    badge.textContent = data.status;
                    badge.dataset.status = data.status;
                    badge.className = `status-badge status-${data.status}`;
                } else if (card && card.classList.contains("listing-card") && data.status === "nieaktualne") {
                    card.remove();
                    if (listingsContainer && listingsContainer.querySelectorAll(".listing-card").length === 0) {
                        listingsContainer.innerHTML =
                            '<p class="empty-state">Brak ogłoszeń spełniających wybrane kryteria.</p>';
                    }
                }
            } catch (err) {
                console.error(err);
                alert("Wystąpił błąd podczas zmiany statusu.");
            }
            return;
        }

        const deleteBtn = event.target.closest(".delete-listing-btn");
        if (deleteBtn) {
            const listingId = deleteBtn.dataset.id;
            if (!confirm("Czy na pewno chcesz usunąć to ogłoszenie?")) {
                return;
            }
            try {
                const response = await fetch(`/api/listings/${listingId}`, {
                    method: "DELETE",
                });
                const data = await response.json();
                if (!response.ok) {
                    alert(data.error || "Brak uprawnień do usunięcia ogłoszenia.");
                    return;
                }
                if (deleteBtn.dataset.redirect) {
                    window.location.href = deleteBtn.dataset.redirect;
                    return;
                }
                const card = deleteBtn.closest(".listing-card");
                if (card) {
                    card.remove();
                }
                if (listingsContainer && listingsContainer.querySelectorAll(".listing-card").length === 0) {
                    listingsContainer.innerHTML =
                        '<p class="empty-state">Brak ogłoszeń spełniających wybrane kryteria.</p>';
                }
            } catch (err) {
                console.error(err);
                alert("Wystąpił błąd podczas usuwania ogłoszenia.");
            }
            return;
        }

        const clickableCard = event.target.closest(".listing-card-clickable");
        if (clickableCard && !event.target.closest("a, button")) {
            const targetUrl = clickableCard.dataset.url;
            if (targetUrl) {
                window.location.href = targetUrl;
            }
        }
    });

    const freeCheckbox = document.getElementById("listing-free");
    const priceInput = document.getElementById("listing-price");
    if (freeCheckbox && priceInput) {
        freeCheckbox.addEventListener("change", () => {
            if (freeCheckbox.checked) {
                priceInput.value = "";
                priceInput.disabled = true;
            } else {
                priceInput.disabled = false;
                priceInput.focus();
            }
        });
    }

    const imageInput = document.getElementById("listing-images");
    const imagePreview = document.getElementById("selected-images-preview");
    if (imageInput && imagePreview && typeof DataTransfer !== "undefined") {
        const accumulatedFiles = new DataTransfer();

        function renderSelectedImagesPreview() {
            imagePreview.innerHTML = "";
            Array.from(accumulatedFiles.files).forEach((file, index) => {
                const item = document.createElement("div");
                item.className = "edit-image-item";

                const img = document.createElement("img");
                img.alt = file.name;
                img.src = URL.createObjectURL(file);
                img.onload = () => URL.revokeObjectURL(img.src);

                const removeBtn = document.createElement("button");
                removeBtn.type = "button";
                removeBtn.className = "btn btn-danger btn-small";
                removeBtn.textContent = "Usuń";
                removeBtn.addEventListener("click", () => {
                    const updated = new DataTransfer();
                    Array.from(accumulatedFiles.files).forEach((f, i) => {
                        if (i !== index) updated.items.add(f);
                    });
                    accumulatedFiles.items.clear();
                    Array.from(updated.files).forEach((f) => accumulatedFiles.items.add(f));
                    imageInput.files = accumulatedFiles.files;
                    renderSelectedImagesPreview();
                });

                item.appendChild(img);
                item.appendChild(removeBtn);
                imagePreview.appendChild(item);
            });
        }

        imageInput.addEventListener("change", () => {
            const existingKeys = new Set(
                Array.from(accumulatedFiles.files).map(
                    (f) => `${f.name}_${f.size}_${f.lastModified}`
                )
            );
            Array.from(imageInput.files).forEach((file) => {
                const key = `${file.name}_${file.size}_${file.lastModified}`;
                if (!existingKeys.has(key)) {
                    accumulatedFiles.items.add(file);
                    existingKeys.add(key);
                }
            });
            imageInput.files = accumulatedFiles.files;
            renderSelectedImagesPreview();
        });
    }
});
