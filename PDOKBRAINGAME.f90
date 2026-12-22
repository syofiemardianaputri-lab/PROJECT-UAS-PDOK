! =========================================================================
! OCEAN_BRAIN_MDS.F90 - OTAK GAME EKSPLORASI BAWAH LAUT (FORTRAN 90)
! Kompatibel dengan Microsoft Developer Studio (Fortran PowerStation / fl32)
! maupun gfortran (-ffree-form).
!
! Semua pengolahan data & logika game dikerjakan 100% oleh Fortran:
!   1. Baca langsung 3 file WOA23 CSV asli (suhu, salinitas, oksigen)
!      lalu simpan cache ringan ke ctd_map1..3.csv agar frame tetap cepat
!   2. Tentukan 4 misi per map langsung dari data WOA23 (bisa pilih 1 misi
!      spesifik lewat id_misi = 1..4, atau 0 = semua 4 misi berurutan)
!   3. Hitung sifat air, fisika kapal selam, dan 4 resource pemain
!   4. Tulis state.txt (untuk dibaca C++) dan laporan_misi.txt
!
! Alur kerja program (sesuai flowchart):
!   START
!     -> Baca input.txt (mode, id_map, seed, [id_misi], kontrol, dt)
!     -> Muat data WOA23 (cache ctd_mapN.csv atau scan file woa23_*.csv)
!     -> Mode 0 (reset): atur posisi awal & aktifkan misi pilihan/berurutan
!     -> Mode 1 (step) : baca state.txt -> update fisika, resource & misi
!     -> Tulis state.txt dan laporan_misi.txt
!   END
! =========================================================================
module ocean_brain
    implicit none

    ! --- Ukuran & jumlah ---
    integer, parameter :: JML_MAP    = 3
    integer, parameter :: JML_MISI   = 4
    integer, parameter :: MAKS_LEVEL = 60
    integer, parameter :: MAKS_KOLOM = 120

    ! --- Konstanta fisika kapal selam ---
    real, parameter :: GRAV         = 9.81      ! m/s2
    real, parameter :: P_ATM        = 101325.0  ! Pa
    real, parameter :: VOL_KAPAL    = 12.0      ! m3
    real, parameter :: MASSA_KOSONG = 11850.0   ! kg
    real, parameter :: MAX_BALLAST  = 1200.0    ! kg
    real, parameter :: LAJU_POMPA   = 80.0      ! kg/detik
    real, parameter :: GAYA_MAJU    = 14000.0   ! N
    real, parameter :: GAYA_MUNDUR  = 11000.0   ! N
    real, parameter :: LAJU_BELOK   = 45.0      ! deg/detik
    real, parameter :: TEKANAN_MAKS = 22.0      ! bar (~205 m)
    real, parameter :: BATAS_PETA   = 235.0     ! m
    real, parameter :: RADIUS_ZONA  = 20.0      ! m
    real, parameter :: LAJU_SAMPLE  = 20.0      ! %/detik
    real, parameter :: DEG2RAD      = 0.017453292

    ! --- Kode efek untuk divisualisasikan C++ (tanpa menang/kalah kaku) ---
    integer, parameter :: EFEK_NORMAL      = 0
    integer, parameter :: EFEK_MELEDAK     = 1   ! hull habis (implosi)
    integer, parameter :: EFEK_BLACKOUT    = 2   ! udara habis
    integer, parameter :: EFEK_POWERDOWN   = 3   ! baterai habis
    integer, parameter :: EFEK_TERMAL      = 4   ! suhu ekstrem
    integer, parameter :: EFEK_MISI_TUNTAS = 5   ! misi selesai

    ! --- Data WOA23 ---
    character(len=30) :: nama_map(JML_MAP)
    real    :: map_lat(JML_MAP), map_lon(JML_MAP)
    real    :: arus_x(JML_MAP), arus_z(JML_MAP)
    real    :: d_ctd(MAKS_LEVEL, JML_MAP), t_ctd(MAKS_LEVEL, JML_MAP)
    real    :: s_ctd(MAKS_LEVEL, JML_MAP), o_ctd(MAKS_LEVEL, JML_MAP)
    integer :: jml_level(JML_MAP)
    logical :: dari_csv(JML_MAP)

    ! --- State kapal selam ---
    integer :: map_aktif, efek_kode, misi_aktif, misi_selesai, info_sample
    integer :: misi_pilihan   ! 0=semua 4 misi berurutan, 1..4=misi terpilih
    integer :: rng_seed
    real    :: pos_x, pos_y, pos_z, vel_x, vel_y, vel_z, yaw
    real    :: ballast, gaya_net, kedalaman, dasar_laut
    real    :: suhu, salinitas, densitas, oksigen, cepat_bunyi
    real    :: tekanan_bar, cahaya
    real    :: hull, udara, baterai, termal, waktu

    ! --- Data 4 misi per map ---
    real    :: m_tx(JML_MISI), m_ty(JML_MISI), m_tz(JML_MISI)
    real    :: m_target_d(JML_MISI), m_progres(JML_MISI), m_jarak(JML_MISI)
    real    :: m_suhu(JML_MISI), m_sal(JML_MISI), m_rho(JML_MISI)
    real    :: m_oks(JML_MISI), m_bunyi(JML_MISI)
    integer :: m_status(JML_MISI)   ! 0=kunci, 1=aktif, 2=selesai

contains

    ! =====================================================================
    ! BAGIAN 1 : BACA DATA WOA23 LANGSUNG DARI FORTRAN (+ CACHE OTOMATIS)
    ! =====================================================================

    subroutine muat_data_woa(paksa_scan)
        logical, intent(in) :: paksa_scan
        integer :: m
        character(len=20) :: nama_cache
        logical :: sukses, semua_cache_ada

        nama_map(1) = 'Palung Mariana (Pasifik)'
        nama_map(2) = 'Laut Merah (Hypersaline)'
        nama_map(3) = 'Fjord Norwegia (Atlantik)'

        map_lat(1) = 11.3
        map_lon(1) = 142.2
        map_lat(2) = 20.0
        map_lon(2) = 38.5
        map_lat(3) = 60.5
        map_lon(3) = 5.0

        arus_x(1) = 0.30
        arus_z(1) = 0.18
        arus_x(2) = -0.22
        arus_z(2) = 0.25
        arus_x(3) = 0.15
        arus_z(3) = -0.28

        d_ctd     = 0.0
        t_ctd     = 0.0
        s_ctd     = 0.0
        o_ctd     = 0.0
        jml_level = 0
        dari_csv  = .false.

        ! Data cadangan (dipakai hanya bila file WOA23 tidak ditemukan)
        call isi_cadangan(1, &
            (/0.0, 25.0, 50.0, 90.0, 130.0, 170.0, 220.0, 280.0/), &
            (/28.5, 28.1, 24.0, 16.5, 11.8, 8.9, 6.8, 5.2/), &
            (/34.50, 34.55, 34.80, 34.70, 34.55, 34.48, 34.45, 34.44/), &
            (/205.0, 205.0, 190.0, 150.0, 110.0, 85.0, 70.0, 60.0/))
        call isi_cadangan(2, &
            (/0.0, 25.0, 50.0, 90.0, 130.0, 170.0, 220.0, 280.0/), &
            (/30.0, 29.2, 27.5, 24.8, 22.6, 21.9, 21.6, 21.5/), &
            (/40.20, 40.35, 40.50, 40.60, 40.65, 40.68, 40.70, 40.70/), &
            (/180.0, 178.0, 165.0, 120.0, 85.0, 70.0, 62.0, 58.0/))
        call isi_cadangan(3, &
            (/0.0, 25.0, 50.0, 90.0, 130.0, 170.0, 220.0, 280.0/), &
            (/6.5, 5.8, 5.2, 4.8, 4.5, 4.2, 4.0, 3.8/), &
            (/18.00, 30.50, 33.80, 34.50, 34.80, 34.90, 34.95, 35.00/), &
            (/340.0, 350.0, 335.0, 320.0, 310.0, 300.0, 295.0, 290.0/))

        ! Cek cache ringan ctd_map1..3.csv lebih dulu agar step tetap cepat
        semua_cache_ada = .true.
        if (.not. paksa_scan) then
            do m = 1, JML_MAP
                write(nama_cache, '(A,I1,A)') 'ctd_map', m, '.csv'
                call baca_cache_ctd(m, nama_cache, sukses)
                if (sukses) then
                    dari_csv(m) = .true.
                else
                    semua_cache_ada = .false.
                end if
            end do
        else
            semua_cache_ada = .false.
        end if

        ! Bila cache belum lengkap (atau mode reset), ekstrak langsung dari WOA23
        if (.not. semua_cache_ada) then
            call ekstrak_woa23_asli()
        end if
    end subroutine muat_data_woa

    subroutine isi_cadangan(m, d, t, s, o)
        integer, intent(in) :: m
        real, intent(in) :: d(8), t(8), s(8), o(8)
        d_ctd(1:8, m) = d
        t_ctd(1:8, m) = t
        s_ctd(1:8, m) = s
        o_ctd(1:8, m) = o
        jml_level(m)  = 8
    end subroutine isi_cadangan

    subroutine ekstrak_woa23_asli()
        real :: dep_t(MAKS_KOLOM), val_t(MAKS_KOLOM, JML_MAP)
        real :: dep_s(MAKS_KOLOM), val_s(MAKS_KOLOM, JML_MAP)
        real :: dep_o(MAKS_KOLOM), val_o(MAKS_KOLOM, JML_MAP)
        logical :: ok_t(MAKS_KOLOM, JML_MAP), ok_s(MAKS_KOLOM, JML_MAP)
        logical :: ok_o(MAKS_KOLOM, JML_MAP)
        logical :: ada_t, ada_s, ada_o
        integer :: nt, ns, no, m, i, j, jo, n, u, ios
        real :: d
        character(len=20) :: nama_cache

        call scan_file_woa('woa23_decav_t00mn01.csv', dep_t, nt, &
                           val_t, ok_t, ada_t)
        call scan_file_woa('woa23_decav_s00mn01.csv', dep_s, ns, &
                           val_s, ok_s, ada_s)
        call scan_file_woa('woa23_all_o00mn01.csv', dep_o, no, &
                           val_o, ok_o, ada_o)

        if (.not. (ada_t .and. ada_s .and. ada_o)) return

        do m = 1, JML_MAP
            n = 0
            do i = 1, nt
                d = dep_t(i)
                if (d > 300.0) exit
                if (.not. ok_t(i, m)) cycle

                ! Cari indeks kedalaman yang cocok pada file S dan O2
                j = cari_indeks_kedalaman(d, dep_s, ns)
                if (j <= 0) cycle
                if (.not. ok_s(j, m)) cycle

                jo = cari_indeks_kedalaman(d, dep_o, no)
                if (jo <= 0) cycle
                if (.not. ok_o(jo, m)) cycle

                if (val_t(i, m) <= -5.0 .or. val_s(j, m) <= 0.0 &
                    .or. val_o(jo, m) < 0.0) cycle

                n = n + 1
                if (n > MAKS_LEVEL) exit
                d_ctd(n, m) = d
                t_ctd(n, m) = val_t(i, m)
                s_ctd(n, m) = val_s(j, m)
                o_ctd(n, m) = val_o(jo, m)
            end do

            if (n >= 3) then
                jml_level(m) = n
                dari_csv(m)  = .true.
                ! Simpan cache lokal agar pemanggilan mode=1 berikutnya cepat
                write(nama_cache, '(A,I1,A)') 'ctd_map', m, '.csv'
                u = 13
                open(unit=u, file=nama_cache, status='replace', action='write', iostat=ios)
                if (ios == 0) then
                    write(u, '(A)') '# depth(m), temp(C), sal(PSU), O2'
                    do i = 1, n
                        write(u, *) d_ctd(i, m), t_ctd(i, m), &
                                    s_ctd(i, m), o_ctd(i, m)
                    end do
                    close(u)
                end if
            end if
        end do
    end subroutine ekstrak_woa23_asli

    subroutine scan_file_woa(nama_file, depths, n_dep, hasil, ok_out, ada)
        character(len=*), intent(in) :: nama_file
        real, intent(out)    :: depths(MAKS_KOLOM)
        integer, intent(out) :: n_dep
        real, intent(out)    :: hasil(MAKS_KOLOM, JML_MAP)
        logical, intent(out) :: ok_out(MAKS_KOLOM, JML_MAP)
        logical, intent(out) :: ada

        integer :: u, ios, pos_colon, m, n_val, k
        real :: lat, lon, best_d(JML_MAP), d_skrg
        real :: tmp_val(MAKS_KOLOM)
        logical :: tmp_ok(MAKS_KOLOM), lat_ok, lon_ok
        character(len=2048) :: baris

        ada    = .false.
        n_dep  = 0
        depths = 0.0
        hasil  = 0.0
        ok_out = .false.
        best_d = 1.0e9

        if (len_trim(nama_file) == 0) return

        u = 10
        open(unit=u, file=nama_file, status='old', action='read', iostat=ios)
        if (ios /= 0) return

        do
            read(u, '(A)', iostat=ios) baris
            if (ios /= 0) exit
            if (len_trim(baris) == 0) cycle

            if (baris(1:1) == '#') then
                pos_colon = index(baris, ':')
                if (pos_colon > 0) then
                    call pecah_koma(baris, pos_colon + 1, depths, &
                                    tmp_ok, n_dep)
                end if
                cycle
            end if

            if (n_dep <= 0) cycle
            call baca_lat_lon(baris, lat, lon, lat_ok, lon_ok)
            if (.not. (lat_ok .and. lon_ok)) cycle

            ! Cek apakah titik ini lebih dekat dari kandidat terbaik
            do m = 1, JML_MAP
                d_skrg = sqrt((lat - map_lat(m))**2 + (lon - map_lon(m))**2)
                if (d_skrg < best_d(m)) then
                    call pecah_koma_setelah_ll(baris, tmp_val, tmp_ok, n_val)
                    if (n_val >= 1 .and. tmp_ok(1)) then
                        best_d(m) = d_skrg
                        do k = 1, min(n_dep, n_val)
                            hasil(k, m)  = tmp_val(k)
                            ok_out(k, m) = tmp_ok(k)
                        end do
                    end if
                end if
            end do
        end do
        close(u)
        ada = (n_dep >= 3)
    end subroutine scan_file_woa

    subroutine baca_lat_lon(baris, lat, lon, lat_ok, lon_ok)
        character(len=*), intent(in) :: baris
        real, intent(out) :: lat, lon
        logical, intent(out) :: lat_ok, lon_ok
        integer :: k1, k2
        character(len=40) :: s1, s2

        lat_ok = .false.
        lon_ok = .false.
        lat    = 0.0
        lon    = 0.0

        k1 = index(baris, ',')
        if (k1 <= 1) return
        k2 = index(baris(k1 + 1:), ',')
        if (k2 <= 1) return
        k2 = k1 + k2

        s1 = baris(1:k1 - 1)
        s2 = baris(k1 + 1:k2 - 1)

        call baca_real_aman(s1, lat, lat_ok)
        call baca_real_aman(s2, lon, lon_ok)
    end subroutine baca_lat_lon

    subroutine pecah_koma_setelah_ll(baris, vals, oks, n_out)
        character(len=*), intent(in) :: baris
        real, intent(out) :: vals(MAKS_KOLOM)
        logical, intent(out) :: oks(MAKS_KOLOM)
        integer, intent(out) :: n_out
        integer :: k1, k2

        n_out = 0
        k1 = index(baris, ',')
        if (k1 <= 0) return
        k2 = index(baris(k1 + 1:), ',')
        if (k2 <= 0) return
        call pecah_koma(baris, k1 + k2 + 1, vals, oks, n_out)
    end subroutine pecah_koma_setelah_ll

    subroutine pecah_koma(teks, mulai, vals, oks, n_out)
        character(len=*), intent(in) :: teks
        integer, intent(in) :: mulai
        real, intent(out) :: vals(MAKS_KOLOM)
        logical, intent(out) :: oks(MAKS_KOLOM)
        integer, intent(out) :: n_out
        integer :: p, q, L, akhir
        character(len=40) :: token

        vals  = 0.0
        oks   = .false.
        n_out = 0
        L = len_trim(teks)
        if (mulai > L .or. mulai < 1) return

        p = mulai
        do while (p <= L .and. n_out < MAKS_KOLOM)
            q = index(teks(p:L), ',')
            n_out = n_out + 1
            if (q == 0) then
                token = teks(p:L)
                p = L + 1
            else
                akhir = p + q - 2
                if (akhir < p) then
                    token = ''
                else
                    token = teks(p:akhir)
                end if
                p = p + q
            end if
            if (len_trim(token) > 0) then
                call baca_real_aman(token, vals(n_out), oks(n_out))
            end if
        end do
    end subroutine pecah_koma

    ! Parser bilangan bulat murni Fortran 90 (tanpa internal list-directed READ)
    subroutine baca_int_aman(str, val, ok)
        character(len=*), intent(in) :: str
        integer, intent(out) :: val
        logical, intent(out) :: ok

        integer :: L, i, sign_m, n_dig, ch, dig, acc

        val = 0
        ok  = .false.
        L   = len_trim(str)
        if (L <= 0) return

        ! Lewati spasi / tab / CR di depan
        i = 1
        do while (i <= L)
            ch = ichar(str(i:i))
            if (ch /= 32 .and. ch /= 9 .and. ch /= 13) exit
            i = i + 1
        end do
        if (i > L) return

        ! Tanda +/- opsional
        sign_m = 1
        if (str(i:i) == '-') then
            sign_m = -1
            i = i + 1
        else if (str(i:i) == '+') then
            i = i + 1
        end if

        acc   = 0
        n_dig = 0
        do while (i <= L)
            ch = ichar(str(i:i))
            if (ch >= 48 .and. ch <= 57) then
                dig = ch - 48
                if (acc > (2147483647 - dig) / 10) then
                    acc = 2147483646
                else
                    acc = acc * 10 + dig
                end if
                n_dig = n_dig + 1
                i = i + 1
            else
                exit
            end if
        end do

        if (n_dig == 0) return

        ! Pastikan sisa karakter hanya spasi / tab / CR
        do while (i <= L)
            ch = ichar(str(i:i))
            if (ch /= 32 .and. ch /= 9 .and. ch /= 13) return
            i = i + 1
        end do

        val = sign_m * acc
        ok  = .true.
    end subroutine baca_int_aman

    ! Memecah baris header input.txt (hingga 4 bilangan bulat: spasi/tab/koma)
    subroutine pecah_header_int(baris, vals, n_out)
        character(len=*), intent(in) :: baris
        integer, intent(out) :: vals(4)
        integer, intent(out) :: n_out

        integer :: L, i, mulai, ch
        logical :: tok_ok

        vals  = 0
        n_out = 0
        L     = len_trim(baris)
        i     = 1

        do while (i <= L .and. n_out < 4)
            do while (i <= L)
                ch = ichar(baris(i:i))
                if (ch /= 32 .and. ch /= 9 .and. ch /= 44 .and. ch /= 13) exit
                i = i + 1
            end do
            if (i > L) exit

            mulai = i
            do while (i <= L)
                ch = ichar(baris(i:i))
                if (ch == 32 .or. ch == 9 .or. ch == 44 .or. ch == 13) exit
                i = i + 1
            end do

            call baca_int_aman(baris(mulai:i - 1), vals(n_out + 1), tok_ok)
            if (.not. tok_ok) return
            n_out = n_out + 1
        end do
    end subroutine pecah_header_int

    ! Parser angka real murni Fortran 90 (tanpa internal list-directed READ)
    subroutine baca_real_aman(str, val, ok)
        character(len=*), intent(in) :: str
        real, intent(out) :: val
        logical, intent(out) :: ok

        integer :: L, i, p, sign_m, sign_e, exp_val, n_dig, n_edig, ch
        double precision :: acc, frac_mul
        logical :: ada_titik

        val = 0.0
        ok  = .false.
        L = len_trim(str)
        if (L <= 0) return

        ! Lewati spasi / tab / CR di depan
        i = 1
        do while (i <= L)
            ch = ichar(str(i:i))
            if (ch /= 32 .and. ch /= 9 .and. ch /= 13) exit
            i = i + 1
        end do
        if (i > L) return

        ! Tanda +/- opsional
        sign_m = 1
        if (str(i:i) == '-') then
            sign_m = -1
            i = i + 1
        else if (str(i:i) == '+') then
            i = i + 1
        end if

        acc       = 0.0d0
        frac_mul  = 0.1d0
        ada_titik = .false.
        n_dig     = 0

        ! Digit bulat & pecahan
        do while (i <= L)
            ch = ichar(str(i:i))
            if (ch >= 48 .and. ch <= 57) then
                if (.not. ada_titik) then
                    acc = acc * 10.0d0 + dble(ch - 48)
                else
                    acc = acc + dble(ch - 48) * frac_mul
                    frac_mul = frac_mul * 0.1d0
                end if
                n_dig = n_dig + 1
                i = i + 1
            else if (str(i:i) == '.' .and. .not. ada_titik) then
                ada_titik = .true.
                i = i + 1
            else
                exit
            end if
        end do

        if (n_dig == 0) return

        ! Eksponen opsional (E/e/D/d)
        exp_val = 0
        sign_e  = 1
        if (i <= L) then
            if (str(i:i) == 'e' .or. str(i:i) == 'E' .or. &
                str(i:i) == 'd' .or. str(i:i) == 'D') then
                i = i + 1
                if (i <= L) then
                    if (str(i:i) == '-') then
                        sign_e = -1
                        i = i + 1
                    else if (str(i:i) == '+') then
                        i = i + 1
                    end if
                end if
                n_edig = 0
                do while (i <= L)
                    ch = ichar(str(i:i))
                    if (ch >= 48 .and. ch <= 57) then
                        if (exp_val < 300) exp_val = exp_val * 10 + (ch - 48)
                        n_edig = n_edig + 1
                        i = i + 1
                    else
                        exit
                    end if
                end do
                if (n_edig == 0) return
            end if
        end if

        ! Pastikan sisa karakter hanya spasi / tab / CR
        do while (i <= L)
            ch = ichar(str(i:i))
            if (ch /= 32 .and. ch /= 9 .and. ch /= 13) return
            i = i + 1
        end do

        ! Terapkan eksponen dengan aman tanpa overflow
        if (acc > 0.0d0 .and. exp_val /= 0) then
            if (sign_e > 0) then
                do p = 1, exp_val
                    acc = acc * 10.0d0
                    if (acc > 1.0d37) return
                end do
            else
                do p = 1, exp_val
                    acc = acc * 0.1d0
                    if (acc < 1.0d-37) then
                        acc = 0.0d0
                        exit
                    end if
                end do
            end if
        end if

        if (acc > 1.0d37) return
        val = real(dble(sign_m) * acc)
        ok  = .true.
    end subroutine baca_real_aman

    ! Memecah 1 baris cache (mendukung pemisah spasi, tab, maupun koma)
    subroutine pecah_4_angka(baris, v1, v2, v3, v4, ok)
        character(len=*), intent(in) :: baris
        real, intent(out) :: v1, v2, v3, v4
        logical, intent(out) :: ok

        integer :: L, i, mulai, cnt, ch
        real :: tmp(4)
        logical :: tok_ok

        v1  = 0.0
        v2  = 0.0
        v3  = 0.0
        v4  = 0.0
        ok  = .false.
        tmp = 0.0

        L   = len_trim(baris)
        i   = 1
        cnt = 0

        do while (i <= L .and. cnt < 4)
            do while (i <= L)
                ch = ichar(baris(i:i))
                if (ch /= 32 .and. ch /= 9 .and. ch /= 44 .and. ch /= 13) exit
                i = i + 1
            end do
            if (i > L) exit

            mulai = i
            do while (i <= L)
                ch = ichar(baris(i:i))
                if (ch == 32 .or. ch == 9 .or. ch == 44 .or. ch == 13) exit
                i = i + 1
            end do

            call baca_real_aman(baris(mulai:i - 1), tmp(cnt + 1), tok_ok)
            if (.not. tok_ok) return
            cnt = cnt + 1
        end do

        if (cnt == 4) then
            v1 = tmp(1)
            v2 = tmp(2)
            v3 = tmp(3)
            v4 = tmp(4)
            ok = .true.
        end if
    end subroutine pecah_4_angka

    function cari_indeks_kedalaman(d, daftar, n) result(idx)
        real, intent(in) :: d, daftar(MAKS_KOLOM)
        integer, intent(in) :: n
        integer :: idx, i
        idx = 0
        do i = 1, n
            if (abs(daftar(i) - d) <= 0.5) then
                idx = i
                return
            end if
        end do
    end function cari_indeks_kedalaman

    subroutine baca_cache_ctd(m, nama_file, sukses)
        integer, intent(in) :: m
        character(len=*), intent(in) :: nama_file
        logical, intent(out) :: sukses
        integer :: u, ios, n
        real :: d, t, s, o
        logical :: parse_ok
        character(len=200) :: baris
        real :: dt(MAKS_LEVEL), tt(MAKS_LEVEL), st(MAKS_LEVEL), ot(MAKS_LEVEL)

        sukses = .false.
        if (len_trim(nama_file) == 0) return

        u = 10
        open(unit=u, file=nama_file, status='old', action='read', iostat=ios)
        if (ios /= 0) return

        n = 0
        do
            read(u, '(A)', iostat=ios) baris
            if (ios /= 0) exit
            if (len_trim(baris) == 0) cycle
            if (baris(1:1) == '#') cycle
            call pecah_4_angka(baris, d, t, s, o, parse_ok)
            if (.not. parse_ok) cycle
            if (d > 300.0 .or. n >= MAKS_LEVEL) exit
            n = n + 1
            dt(n) = d
            tt(n) = t
            st(n) = s
            ot(n) = o
        end do
        close(u)

        if (n >= 3) then
            d_ctd(1:n, m) = dt(1:n)
            t_ctd(1:n, m) = tt(1:n)
            s_ctd(1:n, m) = st(1:n)
            o_ctd(1:n, m) = ot(1:n)
            jml_level(m)  = n
            sukses = .true.
        end if
    end subroutine baca_cache_ctd

    subroutine interpolasi_ctd(m, d, t_out, s_out, o_out)
        integer, intent(in) :: m
        real, intent(in) :: d
        real, intent(out) :: t_out, s_out, o_out
        integer :: i, n
        real :: r

        n = jml_level(m)
        if (d <= d_ctd(1, m)) then
            t_out = t_ctd(1, m)
            s_out = s_ctd(1, m)
            o_out = o_ctd(1, m)
            return
        end if
        if (d >= d_ctd(n, m)) then
            t_out = t_ctd(n, m)
            s_out = s_ctd(n, m)
            o_out = o_ctd(n, m)
            return
        end if
        do i = 1, n - 1
            if (d <= d_ctd(i + 1, m)) then
                r = (d - d_ctd(i, m)) / (d_ctd(i + 1, m) - d_ctd(i, m))
                t_out = t_ctd(i, m) + r * (t_ctd(i + 1, m) - t_ctd(i, m))
                s_out = s_ctd(i, m) + r * (s_ctd(i + 1, m) - s_ctd(i, m))
                o_out = o_ctd(i, m) + r * (o_ctd(i + 1, m) - o_ctd(i, m))
                return
            end if
        end do
    end subroutine interpolasi_ctd

    ! =====================================================================
    ! BAGIAN 2 : INISIALISASI & PENENTUAN 4 MISI OSEANOGRAFI
    ! =====================================================================

    subroutine init_game(id_map, seed_in, id_misi)
        integer, intent(in) :: id_map, seed_in, id_misi
        real :: t0, s0, o0, rho0

        map_aktif = max(1, min(JML_MAP, id_map))
        if (id_misi >= 1 .and. id_misi <= JML_MISI) then
            misi_pilihan = id_misi
        else
            misi_pilihan = 0
        end if

        rng_seed = abs(seed_in)
        if (rng_seed <= 0 .or. rng_seed >= 2147483647) rng_seed = 12345

        call interpolasi_ctd(map_aktif, 0.0, t0, s0, o0)
        rho0 = hitung_densitas(t0, s0)

        pos_x   = 0.0
        pos_y   = 0.0
        pos_z   = 0.0
        vel_x   = 0.0
        vel_y   = 0.0
        vel_z   = 0.0
        yaw     = 0.0
        ballast = batasi(rho0 * VOL_KAPAL - MASSA_KOSONG - 30.0, 0.0, MAX_BALLAST)

        hull    = 100.0
        udara   = 100.0
        baterai = 100.0
        termal  = 100.0
        waktu   = 0.0

        efek_kode = EFEK_NORMAL
        if (misi_pilihan >= 1 .and. misi_pilihan <= JML_MISI) then
            misi_aktif = misi_pilihan
        else
            misi_aktif = 1
        end if
        misi_selesai = 0
        info_sample  = 0

        call tentukan_misi()
        call update_lingkungan()
    end subroutine init_game

    ! Misi 1: Termoklin  (|dT/dz| maks)
    ! Misi 2: Haloklin   (|dS/dz| maks)
    ! Misi 3: Oksiklin   (|dO2/dz| maks)
    ! Misi 4: Sumbu SOFAR (cepat rambat bunyi minimum)
    subroutine tentukan_misi()
        integer :: k, i, n
        real :: v(MAKS_LEVEL), g, gmax, vmin, dz, cx, cz, sb

        n = jml_level(map_aktif)
        do k = 1, JML_MISI
            do i = 1, n
                if (k == 1) then
                    v(i) = t_ctd(i, map_aktif)
                else if (k == 2) then
                    v(i) = s_ctd(i, map_aktif)
                else if (k == 3) then
                    v(i) = o_ctd(i, map_aktif)
                else
                    v(i) = hitung_bunyi(t_ctd(i, map_aktif), &
                                        s_ctd(i, map_aktif), d_ctd(i, map_aktif))
                end if
            end do

            dz = 20.0
            if (k == 4) then
                vmin = v(1)
                dz   = d_ctd(1, map_aktif)
                do i = 2, n
                    if (v(i) < vmin) then
                        vmin = v(i)
                        dz   = d_ctd(i, map_aktif)
                    end if
                end do
            else
                gmax = -1.0
                do i = 1, n - 1
                    if (d_ctd(i + 1, map_aktif) <= d_ctd(i, map_aktif)) cycle
                    g = abs(v(i + 1) - v(i)) / &
                        (d_ctd(i + 1, map_aktif) - d_ctd(i, map_aktif))
                    if (g > gmax) then
                        gmax = g
                        dz   = 0.5 * (d_ctd(i, map_aktif) + &
                                      d_ctd(i + 1, map_aktif))
                    end if
                end do
            end if
            dz = batasi(dz, 20.0, 180.0)

            cx = -100.0 + 200.0 * acak()
            cz = -100.0 + 200.0 * acak()
            sb = tinggi_dasar(cx, cz)
            if (sb > -dz - 10.0) dz = max(20.0, -sb - 10.0)

            m_tx(k)       = cx
            m_ty(k)       = -dz
            m_tz(k)       = cz
            m_target_d(k) = dz
            m_progres(k)  = 0.0
            m_jarak(k)    = 0.0
            m_suhu(k)     = 0.0
            m_sal(k)      = 0.0
            m_rho(k)      = 0.0
            m_oks(k)      = 0.0
            m_bunyi(k)    = 0.0
            m_status(k)   = 0
        end do

        if (misi_pilihan >= 1 .and. misi_pilihan <= JML_MISI) then
            misi_aktif = misi_pilihan
            m_status(misi_pilihan) = 1
        else
            misi_aktif = 1
            m_status(1) = 1
        end if
    end subroutine tentukan_misi

    ! =====================================================================
    ! BAGIAN 3 : FISIKA KAPAL, RESOURCE & CEK MISI
    ! =====================================================================

    subroutine update_simulasi(thrust_in, belok_in, pompa_in, &
                               hover_in, sample_in, dt_in)
        real, intent(in) :: thrust_in, belok_in, pompa_in, dt_in
        integer, intent(in) :: hover_in, sample_in

        real :: thrust, belok, pompa, dt, fwd_x, fwd_z, thrust_f
        real :: h_drag, v_drag, fb, w, massa, ux, uz, ax, ay, az
        real :: min_y, pakai_bat, laju_termal, laju_kapal, batas_laju
        integer :: k, target_selesai

        if (dt_in <= 0.0) return
        dt = min(dt_in, 0.25)

        thrust = batasi(thrust_in, -1.0, 1.0)
        belok  = batasi(belok_in,  -1.0, 1.0)
        pompa  = batasi(pompa_in,  -1.0, 1.0)

        yaw = mod(yaw + belok * LAJU_BELOK * dt, 360.0)
        if (yaw < 0.0) yaw = yaw + 360.0
        fwd_x = sin(yaw * DEG2RAD)
        fwd_z = cos(yaw * DEG2RAD)
        call update_lingkungan()

        if (hover_in == 1) then
            thrust_f = 0.0
            h_drag   = 18000.0
            v_drag   = 18000.0
        else
            if (thrust >= 0.0) then
                thrust_f = thrust * GAYA_MAJU
            else
                thrust_f = thrust * GAYA_MUNDUR
            end if
            ballast = batasi(ballast + pompa * LAJU_POMPA * dt, 0.0, MAX_BALLAST)
            h_drag  = 3200.0
            v_drag  = 350.0
        end if

        fb       = densitas * GRAV * VOL_KAPAL
        w        = (MASSA_KOSONG + ballast) * GRAV
        gaya_net = fb - w
        massa    = MASSA_KOSONG + ballast

        ux = arus_x(map_aktif) * exp(-kedalaman / 150.0)
        uz = arus_z(map_aktif) * exp(-kedalaman / 150.0)

        ax = (thrust_f * fwd_x - (vel_x - ux) * h_drag) / massa
        az = (thrust_f * fwd_z - (vel_z - uz) * h_drag) / massa
        ay = (gaya_net - vel_y * v_drag) / massa

        vel_x = vel_x + ax * dt
        vel_y = vel_y + ay * dt
        vel_z = vel_z + az * dt

        pos_x = batasi(pos_x + vel_x * dt, -BATAS_PETA, BATAS_PETA)
        pos_z = batasi(pos_z + vel_z * dt, -BATAS_PETA, BATAS_PETA)
        pos_y = pos_y + vel_y * dt

        dasar_laut = abs(tinggi_dasar(pos_x, pos_z))
        min_y = -dasar_laut + 2.4
        if (pos_y > 0.0) then
            pos_y = 0.0
            if (vel_y > 0.0) vel_y = 0.0
        else if (pos_y < min_y) then
            pos_y = min_y
            if (vel_y < -3.0) hull = max(0.0, hull - 2.0)
            if (vel_y < 0.0) vel_y = 0.0
        end if

        call update_lingkungan()

        waktu = waktu + dt

        if (tekanan_bar > TEKANAN_MAKS) then
            hull = max(0.0, hull - (tekanan_bar - TEKANAN_MAKS) * 3.0 * dt)
        end if

        if (kedalaman < 5.0) then
            udara = min(100.0, udara + 12.0 * dt)
        else
            udara = max(0.0, udara - 0.16 * dt)
        end if

        pakai_bat = 0.05 + 0.10 * abs(thrust) + 0.03 * abs(pompa)
        if (suhu < 8.0) pakai_bat = pakai_bat * 1.35
        baterai = max(0.0, baterai - pakai_bat * dt)

        if (suhu < 8.0) then
            laju_termal = 0.25 * (8.0 - suhu)
            termal = max(0.0, termal - laju_termal * dt)
        else if (suhu > 28.0) then
            laju_termal = 0.20 * (suhu - 28.0)
            termal = max(0.0, termal - laju_termal * dt)
        else
            termal = min(100.0, termal + 0.50 * dt)
        end if

        info_sample = 0
        k = misi_aktif
        if (k >= 1 .and. k <= JML_MISI) then
            m_jarak(k) = sqrt((m_tx(k) - pos_x)**2 + &
                              (m_ty(k) - pos_y)**2 + &
                              (m_tz(k) - pos_z)**2)
            laju_kapal = sqrt(vel_x**2 + vel_y**2 + vel_z**2)
            batas_laju = 1.5
            if (k == 4) batas_laju = 0.6

            if (m_jarak(k) > RADIUS_ZONA) then
                info_sample = 1
            else if (laju_kapal > batas_laju) then
                info_sample = 2
            else if (sample_in == 1) then
                info_sample  = 3
                m_progres(k) = min(100.0, m_progres(k) + LAJU_SAMPLE * dt)
                m_suhu(k)    = suhu
                m_sal(k)     = salinitas
                m_rho(k)     = densitas
                m_oks(k)     = oksigen
                m_bunyi(k)   = cepat_bunyi
            else
                info_sample = 4
            end if

            if (m_progres(k) >= 100.0) then
                m_status(k)  = 2
                misi_selesai = misi_selesai + 1
                if (misi_pilihan >= 1 .and. misi_pilihan <= JML_MISI) then
                    misi_aktif = 0
                else if (k < JML_MISI) then
                    misi_aktif      = k + 1
                    m_status(k + 1) = 1
                else
                    misi_aktif = 0
                end if
            end if
        end if

        if (misi_pilihan >= 1 .and. misi_pilihan <= JML_MISI) then
            target_selesai = 1
        else
            target_selesai = JML_MISI
        end if

        efek_kode = EFEK_NORMAL
        if (hull <= 0.0) then
            efek_kode = EFEK_MELEDAK
        else if (udara <= 0.0) then
            efek_kode = EFEK_BLACKOUT
        else if (baterai <= 0.0) then
            efek_kode = EFEK_POWERDOWN
        else if (termal <= 0.0) then
            efek_kode = EFEK_TERMAL
        else if (misi_selesai >= target_selesai) then
            efek_kode = EFEK_MISI_TUNTAS
        end if
    end subroutine update_simulasi

    subroutine update_lingkungan()
        kedalaman = max(0.0, -pos_y)
        call interpolasi_ctd(map_aktif, kedalaman, suhu, salinitas, oksigen)
        densitas    = hitung_densitas(suhu, salinitas)
        tekanan_bar = (P_ATM + densitas * GRAV * kedalaman) / 100000.0
        cepat_bunyi = hitung_bunyi(suhu, salinitas, kedalaman)
        cahaya      = exp(-0.045 * kedalaman)
        dasar_laut  = abs(tinggi_dasar(pos_x, pos_z))
        gaya_net    = densitas * GRAV * VOL_KAPAL - &
                      (MASSA_KOSONG + ballast) * GRAV
    end subroutine update_lingkungan

    ! =====================================================================
    ! BAGIAN 4 : BACA INPUT C++ & TULIS STATE / LAPORAN
    ! =====================================================================

    subroutine baca_input(mode, id_map, seed_in, id_misi, thrust, belok, &
                          pompa, hover, sample, dt)
        integer, intent(out) :: mode, id_map, seed_in, id_misi, hover, sample
        real, intent(out)    :: thrust, belok, pompa, dt
        integer :: u, ios, n_hdr
        integer :: hdr(4)
        character(len=200) :: baris

        mode    = 0
        id_map  = 1
        seed_in = 123
        id_misi = 0
        thrust  = 0.0
        belok   = 0.0
        pompa   = 0.0
        hover   = 0
        sample  = 0
        dt      = 0.05

        u = 11
        open(unit=u, file='input.txt', status='old', action='read', iostat=ios)
        if (ios /= 0) return

        read(u, '(A)', iostat=ios) baris
        if (ios /= 0) then
            close(u)
            return
        end if
        call pecah_header_int(baris, hdr, n_hdr)
        if (n_hdr >= 1) mode    = hdr(1)
        if (n_hdr >= 2) id_map  = hdr(2)
        if (n_hdr >= 3) seed_in = hdr(3)
        if (n_hdr >= 4) id_misi = hdr(4)

        read(u, *, iostat=ios) thrust, belok, pompa, hover, sample, dt
        close(u)
    end subroutine baca_input

    subroutine baca_state(sukses)
        logical, intent(out) :: sukses
        integer :: u, ios, k

        sukses       = .false.
        misi_pilihan = 0
        u = 12
        open(unit=u, file='state.txt', status='old', action='read', iostat=ios)
        if (ios /= 0) return

        read(u, *, iostat=ios) map_aktif, efek_kode, misi_aktif, &
                               misi_selesai, info_sample
        if (ios /= 0) then
            close(u)
            return
        end if
        read(u, *, iostat=ios) pos_x, pos_y, pos_z, vel_x, vel_y, vel_z, yaw
        if (ios /= 0) then
            close(u)
            return
        end if
        read(u, *, iostat=ios) kedalaman, dasar_laut, tekanan_bar, &
                               cahaya, ballast, gaya_net
        if (ios /= 0) then
            close(u)
            return
        end if
        read(u, *, iostat=ios) suhu, salinitas, densitas, oksigen, cepat_bunyi
        if (ios /= 0) then
            close(u)
            return
        end if
        read(u, *, iostat=ios) hull, udara, baterai, termal, waktu
        if (ios /= 0) then
            close(u)
            return
        end if
        do k = 1, JML_MISI
            read(u, *, iostat=ios) m_status(k), m_tx(k), m_ty(k), &
                                   m_tz(k), m_progres(k), m_jarak(k)
            if (ios /= 0) then
                close(u)
                return
            end if
            m_target_d(k) = -m_ty(k)
        end do

        ! Baris 10 opsional: 0 = semua 4 misi berurutan, 1..4 = misi pilihan
        read(u, *, iostat=ios) misi_pilihan
        if (ios /= 0) misi_pilihan = 0
        if (misi_pilihan < 0 .or. misi_pilihan > JML_MISI) misi_pilihan = 0

        close(u)
        sukses = .true.
    end subroutine baca_state

    subroutine tulis_state()
        integer :: u, ios, k

        u = 12
        open(unit=u, file='state.txt', status='replace', action='write', iostat=ios)
        if (ios /= 0) return
        write(u, *) map_aktif, efek_kode, misi_aktif, misi_selesai, info_sample
        write(u, *) pos_x, pos_y, pos_z, vel_x, vel_y, vel_z, yaw
        write(u, *) kedalaman, dasar_laut, tekanan_bar, cahaya, ballast, gaya_net
        write(u, *) suhu, salinitas, densitas, oksigen, cepat_bunyi
        write(u, *) hull, udara, baterai, termal, waktu
        do k = 1, JML_MISI
            write(u, *) m_status(k), m_tx(k), m_ty(k), &
                        m_tz(k), m_progres(k), m_jarak(k)
        end do
        write(u, *) misi_pilihan
        close(u)
    end subroutine tulis_state

    subroutine tulis_laporan()
        integer :: u, ios, k, ln
        character(len=20) :: label_misi(JML_MISI)

        label_misi(1) = 'Termoklin'
        label_misi(2) = 'Haloklin'
        label_misi(3) = 'Oksiklin'
        label_misi(4) = 'Sumbu SOFAR'

        u = 20
        open(unit=u, file='laporan_misi.txt', status='replace', action='write', iostat=ios)
        if (ios /= 0) return
        write(u, '(A)') '======================================================'
        write(u, '(A)') '  LAPORAN MISI EKSPLORASI BAWAH LAUT (WOA23)'
        write(u, '(A)') '======================================================'
        ln = max(1, len_trim(nama_map(map_aktif)))
        write(u, '(A,A)') 'Area Perairan : ', nama_map(map_aktif)(1:ln)
        if (dari_csv(map_aktif)) then
            write(u, '(A)') 'Sumber Data   : WOA23 Asli (dibaca langsung Fortran)'
        else
            write(u, '(A)') 'Sumber Data   : profil contoh cadangan'
        end if
        if (misi_pilihan >= 1 .and. misi_pilihan <= JML_MISI) then
            ln = max(1, len_trim(label_misi(misi_pilihan)))
            write(u, '(A,I1,A,A,A)') 'Mode Misi     : Pilihan - Misi ', &
                misi_pilihan, ' (', label_misi(misi_pilihan)(1:ln), ')'
            write(u, '(A,I1,A)')     'Misi Selesai  : ', misi_selesai, ' dari 1'
        else
            write(u, '(A)')          'Mode Misi     : Semua Misi (1-4 berurutan)'
            write(u, '(A,I1,A,I1)')  'Misi Selesai  : ', misi_selesai, &
                                     ' dari ', JML_MISI
        end if
        write(u, '(A,I1)')      'Kode Efek     : ', efek_kode
        write(u, '(A,F7.1,A)')  'Waktu         : ', waktu, ' detik'
        write(u, '(A,F6.1,A)')  'Hull          : ', hull, ' %'
        write(u, '(A,F6.1,A)')  'Udara         : ', udara, ' %'
        write(u, '(A,F6.1,A)')  'Baterai       : ', baterai, ' %'
        write(u, '(A,F6.1,A)')  'Termal        : ', termal, ' %'
        write(u, '(A)') '------------------------------------------------------'
        do k = 1, JML_MISI
            ln = max(1, len_trim(label_misi(k)))
            write(u, '(A,I1,A,A,A,F6.1,A)') 'Misi ', k, ' - ', &
                label_misi(k)(1:ln), ' (target ', m_target_d(k), ' m)'
            if (m_status(k) == 2) then
                write(u, '(A,F6.2,A,F6.2,A,F8.2,A)') '  T=', m_suhu(k), &
                    ' C | S=', m_sal(k), ' PSU | Rho=', m_rho(k), ' kg/m3'
                write(u, '(A,F7.1,A,F8.2,A)') '  O2=', m_oks(k), &
                    ' umol/kg | c=', m_bunyi(k), ' m/s'
            else if (misi_pilihan >= 1 .and. misi_pilihan <= JML_MISI &
                     .and. k /= misi_pilihan) then
                write(u, '(A)') '  (tidak dipilih)'
            else
                write(u, '(A)') '  (belum selesai)'
            end if
        end do
        write(u, '(A)') '======================================================'
        close(u)
    end subroutine tulis_laporan

    ! =====================================================================
    ! FUNGSI FISIKA & BANTU
    ! =====================================================================

    function hitung_densitas(t, s) result(rho)
        real, intent(in) :: t, s
        real :: rho
        rho = 1025.0 + 0.78 * (s - 35.0) - 0.20 * (t - 20.0)
    end function hitung_densitas

    function hitung_bunyi(t, s, d) result(c)
        real, intent(in) :: t, s, d
        real :: c
        c = 1448.96 + 4.591 * t - 5.304e-2 * t**2 + 2.374e-4 * t**3 &
          + 1.340 * (s - 35.0) + 1.630e-2 * d + 1.675e-7 * d**2 &
          - 1.025e-2 * t * (s - 35.0) - 7.139e-13 * t * d**3
    end function hitung_bunyi

    function tinggi_dasar(x, z) result(y_sb)
        real, intent(in) :: x, z
        real :: y_sb
        y_sb = -96.0 - 0.44 * x - 0.22 * z &
             + 20.0 * tanh((-x - 5.0) / 48.0) &
             + 10.0 * sin(x * 0.04) * cos(z * 0.04)
        y_sb = max(-248.0, min(-24.0, y_sb))
    end function tinggi_dasar

    function acak() result(r)
        real :: r
        integer, parameter :: a = 16807, m = 2147483647, q = 127773, rem = 2836
        integer :: hi, lo, tes
        hi  = rng_seed / q
        lo  = mod(rng_seed, q)
        tes = a * lo - rem * hi
        if (tes > 0) then
            rng_seed = tes
        else
            rng_seed = tes + m
        end if
        r = real(rng_seed) / real(m)
    end function acak

    function batasi(x, lo, hi) result(r)
        real, intent(in) :: x, lo, hi
        real :: r
        r = max(lo, min(hi, x))
    end function batasi

end module ocean_brain

! =========================================================================
! PROGRAM PENGHUBUNG (BRIDGE) FORTRAN <-> C++
! =========================================================================
program ocean_brain_main
    use ocean_brain
    implicit none

    integer :: mode_in, id_map_in, seed_in, id_misi_in, hover_in, sample_in
    real    :: thrust_in, belok_in, pompa_in, dt_in
    logical :: state_ada, paksa_scan

    call baca_input(mode_in, id_map_in, seed_in, id_misi_in, &
                    thrust_in, belok_in, pompa_in, hover_in, sample_in, dt_in)

    ! Saat mode=0, scan ulang file WOA23 asli dan segarkan cache ctd_map1..3.csv
    paksa_scan = (mode_in == 0)
    call muat_data_woa(paksa_scan)

    if (mode_in == 1) then
        call baca_state(state_ada)
        if (.not. state_ada) call init_game(id_map_in, seed_in, id_misi_in)
        call update_simulasi(thrust_in, belok_in, pompa_in, &
                             hover_in, sample_in, dt_in)
    else
        call init_game(id_map_in, seed_in, id_misi_in)
    end if

    call tulis_state()
    call tulis_laporan()
end program ocean_brain_main
