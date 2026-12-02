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
                const priceText = item.price ? escapeHtml(item.price) : "Do uzgodnienia";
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
                    <article class="listing-card" data-id="${item.id}">
                        <div class="listing-header">
                            <h3>${escapeHtml(item.title)}</h3>
                            <span class="status-badge status-${escapeHtml(item.status)}" data-status="${escapeHtml(item.status)}">
                                ${escapeHtml(item.status)}
                            </span>
                        </div>
                        <p class="listing-meta">
                            <span>Kategoria: <strong>${escapeHtml(item.category_name)}</strong></span>
                            <span>Autor: <strong>${escapeHtml(item.author_name)}</strong></span>
                            <span>Cena: <strong>${priceText}</strong></span>
                        </p>
                        <p class="listing-description">${escapeHtml(item.description)}</p>
                        <p class="listing-date">Dodano: ${escapeHtml(item.created_at)}</p>
                        ${actionsHtml}
                    </article>
                `;
            })
            .join("");
    }

    async function fetchFilteredListings() {
        if (!filterForm) return;
        const categoryId = document.getElementById("filter-category").value;
        const query = document.getElementById("filter-query").value.trim();

        const params = new URLSearchParams();
        if (categoryId) params.set("category_id", categoryId);
        if (query) params.set("q", query);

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
            fetchFilteredListings();
        });
    }

    if (listingsContainer) {
        listingsContainer.addEventListener("click", async (event) => {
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
                    const card = toggleBtn.closest(".listing-card");
                    const badge = card.querySelector(".status-badge");
                    if (badge) {
                        badge.textContent = data.status;
                        badge.dataset.status = data.status;
                        badge.className = `status-badge status-${data.status}`;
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
                    const card = deleteBtn.closest(".listing-card");
                    if (card) {
                        card.remove();
                    }
                    if (listingsContainer.querySelectorAll(".listing-card").length === 0) {
                        listingsContainer.innerHTML =
                            '<p class="empty-state">Brak ogłoszeń spełniających wybrane kryteria.</p>';
                    }
                } catch (err) {
                    console.error(err);
                    alert("Wystąpił błąd podczas usuwania ogłoszenia.");
                }
            }
        });
    }
});
